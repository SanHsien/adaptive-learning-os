import argparse
from pathlib import Path

from semantic_search import LocalEmbedder, search

MATERIAL = ["熱能會從高溫傳向低溫。","植物透過光合作用製造養分。","三角形內角和為一百八十度。","地球繞著太陽公轉。","水在標準大氣壓下攝氏一百度沸騰。"]
QUERIES = ["溫度差如何影響熱傳遞","綠色生物如何產生食物","三個角加起來是幾度","我們的行星環繞哪顆恆星","開水的沸點是多少","如何預訂機票","電腦密碼忘記怎麼辦","銀行利率怎麼算"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('model_directory', type=Path)
    args = parser.parse_args()
    embed = LocalEmbedder(args.model_directory)
    material = '\n\n'.join(MATERIAL)
    passed = 0
    for index, query in enumerate(QUERIES):
        results = search(query, material, embed)
        expected = [MATERIAL[index]] if index < len(MATERIAL) else []
        actual = [result['text'] for result in results]
        correct = actual == expected
        passed += correct
        print(index + 1, 'PASS' if correct else 'FAIL',
              [(MATERIAL.index(result['text']), round(result['score'], 4))
               for result in results])
    print(f'{passed}/{len(QUERIES)} passed')
    return 0 if passed == len(QUERIES) else 1


if __name__ == '__main__':
    raise SystemExit(main())
