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

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('model_directory', type=Path)
    parser.add_argument('--held-out', action='store_true')
    args = parser.parse_args()
    samples, queries = (HELD_OUT_MATERIAL, HELD_OUT_QUERIES) if args.held_out else (MATERIAL, QUERIES)
    embed = LocalEmbedder(args.model_directory)
    material = '\n\n'.join(samples)
    passed = 0
    for index, query in enumerate(queries):
        results = search(query, material, embed)
        expected = [samples[index]] if index < len(samples) else []
        actual = [result['text'] for result in results]
        correct = actual == expected
        passed += correct
        print(index + 1, 'PASS' if correct else 'FAIL',
              [(samples.index(result['text']), round(result['score'], 4))
               for result in results])
    print(f'{passed}/{len(queries)} passed')
    return 0 if passed == len(queries) else 1


if __name__ == '__main__':
    raise SystemExit(main())
