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



INDEPENDENT_SETS = [
    (
        "physics",
        [
            "聲音由物體振動產生，透過介質傳播。",
            "光線在真空中仍能傳播。",
            "凸透鏡可使平行光線會聚。",
            "磁鐵同性相斥、異性相吸。",
        ],
        [
            ("聲波在沒有空氣的地方能傳遞嗎", (0,)),
            ("什麼東西可以在沒有介質時傳播", (1,)),
            ("凸透鏡怎樣改變光的方向", (2,)),
            ("兩個北極接近會怎樣", (3,)),
            ("怎樣計算光速", ()),
            ("如何測量音量的分貝數", ()),
        ],
    ),
    (
        "finance",
        [
            "單利只以本金計算利息。",
            "複利將前期利息併入本金再計息。",
            "通貨膨脹使貨幣購買力下降。",
            "分散投資可減少個別資產的風險。",
        ],
        [
            ("利息也會再生利息的計息方式", (1,)),
            ("物價上升時同樣的錢能買多少商品", (2,)),
            ("如何避免將所有資產押在單一標的", (3,)),
            ("比較單利和複利的計算原理", (0, 1)),
            ("如何計算匯率", ()),
            ("台灣現在的政策利率是多少", ()),
        ],
    ),
]


def evaluate(samples, cases, embed):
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
    return passed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('model_directory', type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--held-out', action='store_true')
    group.add_argument('--extended', action='store_true')
    group.add_argument('--independent', action='store_true')
    args = parser.parse_args()
    samples, queries = (HELD_OUT_MATERIAL, HELD_OUT_QUERIES) if args.held_out else (MATERIAL, QUERIES)
    cases = [(query, (index,) if index < len(samples) else ())
             for index, query in enumerate(queries)]
    if args.extended:
        samples, cases = EXTENDED_MATERIAL, EXTENDED_CASES
    embed = LocalEmbedder(args.model_directory)
    if args.independent:
        passed = total = 0
        for name, samples, cases in INDEPENDENT_SETS:
            print(name)
            passed += evaluate(samples, cases, embed)
            total += len(cases)
        print(f'{passed}/{total} total passed')
        return 0 if passed == total else 1
    return 0 if evaluate(samples, cases, embed) == len(cases) else 1


if __name__ == '__main__':
    raise SystemExit(main())
