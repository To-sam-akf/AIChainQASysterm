import json
from pathlib import Path
from aika.agents.research_review import _quantity_values
rows=[json.loads(x) for x in Path('/home/sanmu/AIQASYS/docs/project-tracking/rr01-review09-evidence/additional.log').read_text().splitlines()]
for row in rows:
 if 'probe' not in row:continue
 links=[link for r in row['requirements'] for span in r['answer_spans'] for link in span['evidence']]
 exact=all(row['source'][link['source_start']:link['source_end']]==link['quote'] for link in links)
 preserved=row['final'].startswith(row['answer']) and row['edits']==[]
 values=sorted(_quantity_values(row['source'],{'metric':'净利润','dimension':'money'}))
 print(json.dumps({'probe':row['probe'],'source_positions_exact':exact,'original_text_preserved':preserved,'profit_money_values':values},ensure_ascii=False))
 assert exact and preserved
