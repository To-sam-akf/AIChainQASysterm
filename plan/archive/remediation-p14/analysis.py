"""Pure P9-compatible comparisons, always excluding censored observations."""
import math
import statistics


def complete_values(rows,metric):
    return [r[metric] for r in rows if r['status']=='completed' and r.get(metric) is not None
            and math.isfinite(r[metric])]


def describe(values):
    return dict(n=len(values),median=statistics.median(values) if values else None,
                min=min(values) if values else None,max=max(values) if values else None)


def compare(base_rows,new_rows,metric,kind,thresholds,*,correctness=False):
    base,new = complete_values(base_rows,metric),complete_values(new_rows,metric)
    rule = thresholds[kind]
    required = rule['minimum_complete_repeats_per_group']
    result = dict(metric=metric,kind=kind,base=describe(base),new=describe(new),
        censored_counts=[sum(r['status']=='unfinished' for r in base_rows),
                         sum(r['status']=='unfinished' for r in new_rows)])
    if len(base)!=required or len(new)!=required:
        return {**result,'decision':'not_evaluable','reason':'three complete samples required; bounds excluded'}
    bm,nm = statistics.median(base),statistics.median(new)
    absolute = nm-bm if kind=='C_vs_B' else bm-nm
    relative = absolute/bm if bm>0 else None
    met = relative is not None and (
        absolute>=rule['absolute_increase_s_gte'] and relative>=rule['relative_increase_gte']
        if kind=='C_vs_B' else absolute>=rule['absolute_reduction_s_gte'] and relative>=rule['relative_reduction_gte'] and correctness)
    overlap = max(0,min(max(base),max(new))-max(min(base),min(new)))
    width = min(max(base)-min(base),max(new)-min(new))
    heavy = overlap/width>=.5 if width>0 else min(base)==max(base)==min(new)==max(new)
    return {**result,'decision':'candidate' if met else 'not_met','absolute_s':absolute,
            'relative':relative,'heavy_overlap':heavy,'any_range_overlap':max(min(base),min(new))<=min(max(base),max(new)),
            'followup':'待更多复测' if heavy else None,
            'official_D_metric':kind!='D_vs_C' or metric==rule['metric']}
