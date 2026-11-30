"""Complete physical PDF pages, BM25 postings and source-grounded directed edges."""
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import unicodedata


def digest(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def normalized(text):
    return ''.join(unicodedata.normalize('NFKC', text).split()).lower()


def tokens(text):
    """Version 1: lowercase ASCII words/numbers and CJK unigrams+bigrams."""
    out = []
    for word in re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+', unicodedata.normalize('NFKC', text).lower()):
        if re.fullmatch(r'[a-z0-9]+', word):
            out.append(word)
        else:
            out.extend(word)
            out.extend(word[i:i+2] for i in range(len(word)-1))
    return out


def page_id(pdf_sha, page, text):
    return 'hr03_page_' + digest(f'{pdf_sha}:{page}:{digest(text)}')


def open_readonly(path):
    connection = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA query_only=ON')
    return connection


def build_corpus(root, target, snapshot):
    """No task/question/gold file access. The entire nine-report source scope is fixed."""
    root, target = Path(root), Path(target)
    if target.exists():
        raise ValueError('refuse to overwrite corpus')
    reports = json.loads((root/'docs/hr01/rounds/r04/download-request.json').read_text())
    extraction = {r['report_id']:r for r in json.loads((root/'docs/hr01/rounds/r04/extraction.json').read_text())}
    pages, input_hashes = [], {}
    for report in reports:
        pdf = root/report['local_path']
        actual = digest(pdf.read_bytes())
        if actual != report['sha256']:
            raise ValueError('PDF hash mismatch: ' + report['report_id'])
        entry = extraction[report['report_id']]
        source = root/entry['extracted_path']
        raw = source.read_bytes()
        if digest(raw) != entry['extracted_sha256']:
            raise ValueError('extracted source hash mismatch')
        texts = raw.decode('utf-8').split('\f')
        if texts and not texts[-1].strip():
            texts.pop()
        if len(texts) != int(report['pages']):
            raise ValueError('physical page count mismatch')
        input_hashes[report['local_path']] = actual
        input_hashes[entry['extracted_path']] = digest(raw)
        for page, text in enumerate(texts, 1):
            pages.append({'chunk_id':page_id(actual,page,text),'report_id':report['report_id'],
                'pdf_path':report['local_path'],'pdf_sha256':actual,'physical_page':page,
                'printed_page':None, 'printed_page_note':'not inferred for uninspected pages',
                'extracted_path':entry['extracted_path'],'text':text,'text_sha256':digest(text),
                'char_start':0,'char_end':len(text),'company':report['company'],'title':report['title'],
                'published_at':report['published_at'],'time_key':('annual:'+report['year']) if report['kind']=='annual' else 'report:'+report['published_at']})
    snapshot = Path(snapshot)
    if snapshot.suffix == '.csv':
        with snapshot.open() as stream:
            edges = [{'head':r['head_name'],'relation':r['relation'],'tail':r['tail_name'],'properties':r}
                     for r in csv.DictReader(stream)]
        snap = {'backend':'isolated curated_merged CSV source graph; not live Neo4j','edges':edges}
    else:
        snap = json.loads(snapshot.read_text())
    by_page = {(p['report_id'],p['physical_page']):p for p in pages}
    kept, reasons = [], Counter()
    for edge in snap['edges']:
        props = edge['properties']
        try:
            page = by_page[(props.get('source_report_id'),int(props.get('page','')))]
        except (ValueError,TypeError,KeyError):
            reasons['outside_scope_or_invalid_page'] += 1
            continue
        quote = props.get('evidence','')
        if len(normalized(quote)) < 8 or normalized(quote) not in normalized(page['text']):
            reasons['unlocated_quote'] += 1
            continue
        if not edge['head'] or not edge['tail'] or not props.get('relation_id'):
            reasons['missing_identity'] += 1
            continue
        kept.append({**edge,'chunk_id':page['chunk_id'],'time_key':page['time_key'],
                     'source_semantics_status':'automatic_not_human_verified'})
    target.parent.mkdir(parents=True,exist_ok=True)
    graph_target = target.with_suffix('.graph.sqlite')
    if graph_target.exists():
        raise ValueError('refuse to overwrite graph index')
    db = sqlite3.connect(target)
    try:
        db.executescript('CREATE TABLE pages(chunk_id TEXT PRIMARY KEY,body TEXT NOT NULL,length INTEGER NOT NULL);'
                        'CREATE TABLE postings(term TEXT,chunk_id TEXT,tf INTEGER,PRIMARY KEY(term,chunk_id));')
        for page in pages:
            terms = Counter(tokens(page['company']+' '+page['title']+' '+page['text']))
            db.execute('INSERT INTO pages VALUES(?,?,?)',(page['chunk_id'],json.dumps(page,ensure_ascii=False),sum(terms.values())))
            db.executemany('INSERT INTO postings VALUES(?,?,?)',[(term,page['chunk_id'],tf) for term,tf in terms.items()])
        db.commit()
    finally:
        db.close()
    graph_db = sqlite3.connect(graph_target)
    graph_db.execute('CREATE TABLE edges(edge_id INTEGER PRIMARY KEY,body TEXT NOT NULL)')
    graph_db.executemany('INSERT INTO edges(body) VALUES(?)',[(json.dumps(e,ensure_ascii=False),) for e in kept])
    graph_db.commit()
    graph_db.close()
    return {'pages':len(pages),'reports':len(reports),'raw_characters':sum(len(p['text']) for p in pages),
            'inputs':input_hashes,'sqlite_sha256':digest(target.read_bytes()),
            'graph':{'backend':snap['backend'],'index_file':graph_target.name,'index_sha256':digest(graph_target.read_bytes()),
                     'snapshot_sha256':digest(Path(snapshot).read_bytes()),
                     'snapshot_edges':len(snap['edges']),'located_edges':len(kept),'excluded':dict(reasons),
                     'semantics':'automatic; quotation location alone does not establish relationship truth'},
            'bm25':{'tokenizer':'nfkc_ascii_cjk_unigram_bigram_v1','k1':1.5,'b':0.75},
            'chunk_policy':'entire physical page, new content-addressed IDs; no historical chunk recovery'}


class PageStore:
    def __init__(self, path):
        self.db = open_readonly(path)

    def get(self, chunk_id):
        row = self.db.execute('SELECT body FROM pages WHERE chunk_id=?',(chunk_id,)).fetchone()
        if not row:
            raise ValueError('unknown source chunk')
        page = json.loads(row['body'])
        if digest(page['text']) != page['text_sha256'] or page_id(page['pdf_sha256'],page['physical_page'],page['text']) != chunk_id:
            raise ValueError('source content identity mismatch')
        return page


class BM25:
    def __init__(self, path):
        self.db = open_readonly(path)
        self.lengths = {r['chunk_id']:r['length'] for r in self.db.execute('SELECT chunk_id,length FROM pages')}
        self.average = sum(self.lengths.values())/max(1,len(self.lengths))

    def search(self, query, limit):
        scores = Counter()
        n = len(self.lengths)
        for term in sorted(set(tokens(query))):
            rows = self.db.execute('SELECT chunk_id,tf FROM postings WHERE term=?',(term,)).fetchall()
            idf = math.log(1+(n-len(rows)+0.5)/(len(rows)+0.5))
            for row in rows:
                tf, cid = row['tf'],row['chunk_id']
                scores[cid] += idf*tf*2.5/(tf+1.5*(0.25+0.75*self.lengths[cid]/max(1,self.average)))
        return [{'chunk_id':cid,'score':score} for cid,score in sorted(scores.items(),key=lambda x:(-x[1],x[0]))[:limit]]


class SourceGraph:
    """Bounded two-hop graph expansion over the actual source graph snapshot (CSV or Neo4j).

    Traversal may find incoming edges, but source head/tail are never reversed.
    Only same-time edges may extend a path. Paths are retrieval hints, not truth.
    """
    def __init__(self, path, *, max_expansions=500, max_hops=2):
        if type(max_expansions) is not int or max_expansions <= 0 or max_hops != 2:
            raise ValueError('invalid graph expansion budget (two hops required)')
        db = open_readonly(path)
        self.last_usage = None
        self.edges = [json.loads(row['body']) for row in db.execute('SELECT body FROM edges ORDER BY edge_id')]
        db.close()
        self.max_expansions = max_expansions
        self.identity = {'backend':'isolated source graph snapshot','max_seeds':8,'max_hops':max_hops,'max_expansions':max_expansions,
                         'semantics':'automatic; retrieval hints only; not verified paths'}

    def search(self, query, limit):
        q = normalized(query)
        names = {e[k] for e in self.edges for k in ('head','tail') if len(normalized(e[k]))>=2 and normalized(e[k]) in q}
        frontier = [(name,None,[]) for name in sorted(names)[:8]]
        hits, expanded = {}, 0
        for hop in range(1,3):
            next_frontier = []
            for name,time_key,path in frontier:
                for edge in self.edges:
                    if expanded >= self.max_expansions:
                        break
                    if name not in (edge['head'],edge['tail']) or (time_key and time_key != edge['time_key']):
                        continue
                    rid = edge['properties']['relation_id']
                    if rid in path:
                        continue
                    expanded += 1
                    cid = edge['chunk_id']
                    record = {'head':edge['head'],'relation':edge['relation'],'tail':edge['tail'],
                              'time_key':edge['time_key'],'edge_id':rid,'edge_path':path+[rid],
                              'traversal_hops':hop,'source_semantics_status':edge['source_semantics_status']}
                    hit = hits.setdefault(cid,{'chunk_id':cid,'score':0.0,'edges':[]})
                    hit['score'] += 1/hop
                    hit['edges'].append(record)
                    other = edge['tail'] if name == edge['head'] else edge['head']
                    next_frontier.append((other,edge['time_key'],path+[rid]))
                if expanded >= self.max_expansions:
                    break
            frontier = next_frontier
        self.last_usage = {'matched_seed_names':sorted(names)[:8],'expanded_edges':expanded,
                           'expansion_cap':self.max_expansions,'cap_reached':expanded>=self.max_expansions,'matched_pages':len(hits)}
        return sorted(hits.values(),key=lambda r:(-r['score'],r['chunk_id']))[:limit]
