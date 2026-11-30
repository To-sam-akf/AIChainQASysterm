"""Download/load the explicitly selected CPU model into this worktree only."""
from fastembed import TextEmbedding

model = TextEmbedding(model_name='BAAI/bge-small-zh-v1.5', cache_dir='docs/hr03/runtime/model-cache',
                      threads=4, providers=['CPUExecutionProvider'])
print({'model':model.model_name, 'dimension':len(next(model.query_embed('液冷预检')))})
