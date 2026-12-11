import argparse
from pathlib import Path

from semantic_search import LocalEmbedder, search

MATERIAL = [
    "熱能會從高溫傳向低溫。",
    "植物透過光合作用製造養分。",
    "三角形內角和為一百八十度。",
    "地球繞著太陽公轉。",
    "水在標準大氣壓下攝氏一百度沸騰。",
]
QUERIES = [
    "溫度差如何影響熱傳遞",
    "綠色生物如何產生食物",
    "三個角加起來是幾度",
    "我們的行星環繞哪顆恆星",
    "開水的沸點是多少",
    "如何預訂機票",
    "電腦密碼忘記怎麼辦",
    "銀行利率怎麼算",
]


HELD_OUT_MATERIAL = [
    "月球的引力主要造成潮汐。",
    "血液中的紅血球運送氧氣。",
    "碳酸鈣與酸反應會產生二氧化碳。",
    "正方形面積是邊長的平方。",
]
HELD_OUT_QUERIES = [
    "海水漲退的原因",
    "人體如何運輸氧",
    "石灰石遇酸會釋出什麼氣體",
    "已知邊長怎麼求正方形面積",
    "如何修理腳踏車",
    "如何拍攝照片",
]

EXTENDED_MATERIAL = [
    "蒸發時液體表面分子逸出成為氣體。",
    "水蒸氣遇冷凝結成小水滴。",
    "蒸發會吸收周圍熱量，使剩餘液體降溫。",
    "電流通過導線會產生磁場。",
    "長方形面積等於長乘寬。",
    "酸鹼中和反應通常產生鹽和水。",
]
EXTENDED_CASES = [
    ("蒸發的過程與冷卻效果", (0, 2)),
    ("霧是怎麼形成的", (1,)),
    ("如何計算矩形面積", (4,)),
    ("通電後為什麼會有磁力", (3,)),
    ("中和作用的生成物", (5,)),
    ("如何辦理護照", ()),
    ("如何求圓的周長", ()),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('model_directory', type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--held-out', action='store_true')
    group.add_argument('--extended', action='store_true')
    args = parser.parse_args()
    samples, queries = (HELD_OUT_MATERIAL, HELD_OUT_QUERIES) if args.held_out else (MATERIAL, QUERIES)
    cases = [(query, (index,) if index < len(samples) else ())
             for index, query in enumerate(queries)]
    if args.extended:
        samples, cases = EXTENDED_MATERIAL, EXTENDED_CASES
    embed = LocalEmbedder(args.model_directory)
    material = '\n\n'.join(samples)
    passed = 0
    for index, (query, expected_indices) in enumerate(cases):
        results = search(query, material, embed)
        expected = {samples[i] for i in expected_indices}
        actual = {result['text'] for result in results}
        correct = actual == expected
        passed += correct
        print(index + 1, 'PASS' if correct else 'FAIL',
              [(samples.index(result['text']), round(result['score'], 4))
               for result in results])
    print(f'{passed}/{len(cases)} passed')
    return 0 if passed == len(cases) else 1


if __name__ == '__main__':
    raise SystemExit(main())
