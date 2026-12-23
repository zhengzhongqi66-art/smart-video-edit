"""Rebuild catalogue positions from a saved public Google Fonts directory, offline.

Rank within the entire script subset and Google category, *before* checking
local availability, license, weight or coverage. Equal popularity shares rank.
"""
from collections import defaultdict
from bisect import bisect_left

SUBSETS = {"sc": "chinese-simplified", "tc": "chinese-traditional", "hk": "chinese-hongkong",
           "latin": "latin", "jp": "japanese"}
CATEGORIES = {"Sans Serif": "sans", "Serif": "serif", "Handwriting": "handwriting",
              "Display": "display", "Monospace": "mono"}


def positions(directory):
    groups = defaultdict(dict)
    for item in directory["familyMetadataList"]:
        value = item["popularity"]
        if type(value) is not int or value < 0:
            raise ValueError("热度快照中有无效数值")
        for script, subset in SUBSETS.items():
            if subset in item["subsets"]:
                group = groups[script, CATEGORIES[item["category"]]]
                if item["family"] in group:
                    raise ValueError("快照内字体家族重复")
                group[item["family"]] = value
    result = {}
    for (script, category), records in groups.items():
        values = sorted(records.values())
        for family, value in records.items():
            result[script, family] = dict(category=category, popularity=value,
                                          rank=1 + bisect_left(values, value), total=len(values))
    return result
