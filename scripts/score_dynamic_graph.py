#!/usr/bin/env python3
"""Score recorded graph predictions without models, databases or network calls."""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser(description='独立比较冻结的动态图标注与已记录预测')
    parser.add_argument('--corpus',required=True,type=Path)
    parser.add_argument('--gold',required=True,type=Path)
    parser.add_argument('--predictions',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from aika.eval.dynamic_graph import load_corpus,score
    result=score(load_corpus(args.corpus),json.loads(args.gold.read_text()),json.loads(args.predictions.read_text()))
    # Never overwrite historical evaluation reports.
    with args.output.open('x') as output:
        output.write(json.dumps(result,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__': main()
