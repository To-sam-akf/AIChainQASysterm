"""Actual local embedding and bounded remote HyDE; imported lazily by ports."""
import datetime
import fcntl
import importlib.metadata
import json
import os
from pathlib import Path
import time
import urllib.request

from .corpus import digest, open_readonly

MODEL = 'BAAI/bge-small-zh-v1.5'
DIMENSION = 512


class Embedder:
    def __init__(self, cache_dir):
        from fastembed import TextEmbedding
        from tokenizers import Tokenizer
        if importlib.metadata.version('fastembed') != '0.9.1':
            raise ValueError('unexpected embedding implementation version')
        self.model = TextEmbedding(model_name=MODEL,cache_dir=str(cache_dir),threads=4,
                                   providers=['CPUExecutionProvider'],local_files_only=True)
        files = sorted(Path(cache_dir).rglob('tokenizer.json'))
        if len(files) != 1:
            raise ValueError('ambiguous tokenizer identity')
        self.tokenizer = Tokenizer.from_file(str(files[0]))
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()

    def segments(self, text, prefix=''):
        # Every character represented; recursively shrink if actual tokenizer exceeds 500.
        work = [text[i:i+240] for i in range(0,len(text),240)] or ['']
        output = []
        while work:
            part = work.pop(0)
            if len(self.tokenizer.encode(prefix+part).ids) > 500:
                if len(part) <= 1:
                    raise ValueError('embedding prefix alone exceeds token budget')
                half = len(part)//2
                work[0:0] = [part[:half],part[half:]]
            else:
                output.append((prefix+part,max(1,len(part))))
        return output

    def vector(self, text, prefix='', query=False):
        import numpy as np
        segments = self.segments(text,prefix)
        method = self.model.query_embed if query else self.model.passage_embed
        vectors = np.asarray(list(method([s[0] for s in segments],batch_size=32)),dtype=np.float32)
        if vectors.shape != (len(segments),DIMENSION) or not np.isfinite(vectors).all():
            raise ValueError('invalid actual model vectors')
        vector = np.average(vectors,axis=0,weights=[s[1] for s in segments])
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or norm <= 0:
            raise ValueError('invalid vector norm')
        return (vector/norm).astype(np.float32),len(segments)


def build_vectors(corpus, output, cache):
    import numpy as np
    output = Path(output)
    if output.exists():
        raise ValueError('refuse to overwrite vector index')
    embedder = Embedder(cache)
    db = open_readonly(corpus)
    ids, vectors, segment_counts = [], [], []
    start = time.monotonic()
    for i,row in enumerate(db.execute('SELECT body FROM pages ORDER BY chunk_id')):
        page = json.loads(row['body'])
        prefix = (page['company']+' '+page['title']+' ')[:100]
        vector,count = embedder.vector(page['text'],prefix)
        ids.append(page['chunk_id']); vectors.append(vector); segment_counts.append(count)
        if (i+1) % 100 == 0:
            print(json.dumps({'embedded_pages':i+1,'elapsed_seconds':round(time.monotonic()-start,2)}),flush=True)
    db.close()
    np.savez(output,ids=np.asarray(ids),vectors=np.asarray(vectors),segment_counts=np.asarray(segment_counts))
    files = {str(p.relative_to(Path(cache))):digest(p.read_bytes()) for p in sorted(Path(cache).rglob('*'))
             if p.is_file() and p.suffix not in {'.lock','.incomplete'} and 'refs' not in p.parts}
    manifest = {'model':MODEL,'dimension':DIMENSION,'fastembed':'0.9.1','provider':'CPUExecutionProvider',
                'tokenizers':importlib.metadata.version('tokenizers'),
                'numpy':importlib.metadata.version('numpy'),'onnxruntime':importlib.metadata.version('onnxruntime'),
                'corpus_sha256':digest(Path(corpus).read_bytes()),'index_sha256':digest(output.read_bytes()),
                'pages':len(ids),'segments':sum(segment_counts),'maximum_segments_per_page':max(segment_counts),
                'segmentation':'240 character initial slices, actual untruncated tokenizer <=500 tokens; repeated metadata prefix <=100 chars',
                'pooling':'character-weighted mean of all segment embeddings, L2 normalized',
                'model_file_hashes':files,'elapsed_seconds':time.monotonic()-start}
    return manifest


class VectorSearch:
    def __init__(self,index,manifest,corpus,cache):
        import numpy as np
        meta = json.loads(Path(manifest).read_text())
        if meta['model'] != MODEL or meta['dimension'] != DIMENSION:
            raise ValueError('embedding model identity/dimension mismatch')
        if digest(Path(index).read_bytes()) != meta['index_sha256'] or digest(Path(corpus).read_bytes()) != meta['corpus_sha256']:
            raise ValueError('vector/corpus hash mismatch')
        for relative,sha in meta['model_file_hashes'].items():
            if digest((Path(cache)/relative).read_bytes()) != sha:
                raise ValueError('model artifact hash mismatch')
        data = np.load(index,allow_pickle=False)
        self.ids, self.vectors = data['ids'],data['vectors']
        if self.vectors.shape != (len(self.ids),DIMENSION) or len(set(self.ids)) != len(self.ids) or not np.isfinite(self.vectors).all():
            raise ValueError('malformed vector index')
        if not np.allclose(np.linalg.norm(self.vectors,axis=1),1,atol=1e-4):
            raise ValueError('vector normalization mismatch')
        self.embedder = Embedder(cache)

    def search(self, query, limit):
        import numpy as np
        vector,count = self.embedder.vector(query,query=True)
        scores = self.vectors @ vector
        order = sorted(range(len(scores)),key=lambda i:(-float(scores[i]),str(self.ids[i])))[:limit]
        return [{'chunk_id':str(self.ids[i]),'score':float(scores[i]),'query_embedding_segments':count} for i in order]


class HyDE:
    """No retries/cache. Persist global call reservations before HTTP, maximum two."""
    def __init__(self, ledger):
        self.ledger = Path(ledger)
        self.last_metadata = None
        self.last_usage = None

    def generate(self, question):
        self.last_metadata = {'status':'not_reserved'}
        self.last_usage = None
        key = os.environ.get('ANTHROPIC_API_KEY','')
        base = os.environ.get('ANTHROPIC_BASE_URL','').rstrip('/')
        model = os.environ.get('ANTHROPIC_MODEL','')
        # DeepSeek exposes Anthropic and OpenAI protocols with the same account key.
        # Normalize only this exact official origin/path, never arbitrary endpoints.
        if base == 'https://api.deepseek.com/anthropic':
            base = 'https://api.deepseek.com'
        if base != 'https://api.deepseek.com' or model != 'deepseek-v4-pro' or not key:
            self.last_metadata = {'status':'rejected','error_type':'ValueError','reason':'environment'}
            raise ValueError('explicit supported DeepSeek environment required')
        messages = [{'role':'system','content':'生成一段用于检索的中文假想资料，最多160字。仅扩展问题的术语与可能的描述；这是未经证实的假设，不得声称查阅资料，不给投资建议。'},
                    {'role':'user','content':question}]
        prompt_bytes = len(json.dumps(messages,ensure_ascii=False).encode())
        if prompt_bytes > 4096:
            self.last_metadata = {'status':'rejected','error_type':'ValueError','reason':'prompt_bytes','prompt_bytes':prompt_bytes}
            raise ValueError('HyDE prompt exceeds preflight cap')
        self.ledger.parent.mkdir(parents=True,exist_ok=True)
        observed = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with self.ledger.open('a+') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX)
            stream.seek(0)
            reservations = [json.loads(line) for line in stream if line.strip()]
            if len(reservations)>=2:
                self.last_metadata = {'status':'cap_exhausted','error_type':'ValueError','reservation':None}
                raise ValueError('global two-request preflight cap exhausted')
            index = len(reservations)+1
            stream.write(json.dumps({'reservation':index,'observed_at':observed,'model':model,'prompt_bytes':prompt_bytes,
                                     'max_tokens':192,'thinking':False,'retries':0})+'\n')
            stream.flush(); os.fsync(stream.fileno())
        payload = {'model':model,'messages':messages,'max_tokens':192,'thinking':{'type':'disabled'},'stream':False}
        request = urllib.request.Request(base+'/chat/completions',data=json.dumps(payload).encode(),
            headers={'Content-Type':'application/json','Authorization':'Bearer '+key})
        start = time.monotonic()
        try:
            with urllib.request.urlopen(request,timeout=45) as response:
                result = json.load(response)
            choice = result['choices'][0]
            answer = choice['message']['content']
            metadata = {'status':'completed','reservation':index,'requested_model':model,'returned_model':result.get('model'),
                        'usage':result.get('usage'),'finish_reason':choice.get('finish_reason'),
                        'elapsed_seconds':time.monotonic()-start,'actual_billed_usd':None,
                        'cost_status':'actual bill unknown; usage retained; peak cap for 2 requests <0.02 USD'}
            self.last_metadata = metadata
            self.last_usage = metadata.get('usage')
            self.ledger.with_name('hyde-response-'+str(index)+'.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')
            return {'text':answer,**metadata}
        except Exception as exc:
            failure = {'reservation':index,'status':'failed','error_type':type(exc).__name__,
                       'http_status':getattr(exc,'code',None),'cause_type':type(getattr(exc,'reason',None)).__name__,
                       'elapsed_seconds':time.monotonic()-start,'usage':None,'actual_billed_usd':None}
            self.last_metadata = failure
            self.last_usage = None
            self.ledger.with_name('hyde-response-'+str(index)+'.json').write_text(json.dumps(failure)+'\n')
            raise
