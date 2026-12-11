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



FRESH_SETS = [
    (
        "biology",
        [
            "腎臟過濾血液並調節體內水分與電解質。",
            "肺泡是肺部氣體交換的主要場所。",
            "胰島素促進細胞攝取葡萄糖，使血糖下降。",
            "疫苗訓練免疫系統辨識特定病原體。",
            "消化酵素將食物中的大分子分解為較小分子。",
            "小腸絨毛增加吸收營養的表面積。",
        ],
        [
            ("哪個器官負責清除血液廢物並維持水分平衡", (0,)),
            ("吸進的氧氣主要在哪裡進入血液", (1,)),
            ("哪一種激素可以降低血液中的糖濃度", (2,)),
            ("預防接種如何讓身體認得病菌", (3,)),
            ("食物分解及養分吸收各有哪些構造或物質參與", (4, 5)),
            ("如何判斷骨折的位置", ()),
            ("肺癌的五年存活率是多少", ()),
            ("紅血球的平均壽命", ()),
        ],
    ),
    (
        "economics",
        [
            "機會成本是選擇某方案時放棄的最佳替代方案價值。",
            "需求價格彈性衡量需求量對價格變動的敏感程度。",
            "市場均衡發生在供給量等於需求量時。",
            "價格上限低於均衡價格時可能造成短缺。",
            "固定成本不隨短期產量變化。",
            "邊際成本是多生產一單位所增加的成本。",
        ],
        [
            ("選擇工作而不繼續進修所犧牲的最佳替代利益叫什麼", (0,)),
            ("售價漲百分之一時購買量的反應如何衡量", (1,)),
            ("買方想買的數量和賣方願賣的數量相同時稱什麼", (2,)),
            ("政府把最高售價訂得比市場均衡還低會有什麼結果", (3,)),
            ("比較產量不變動的支出與額外生產一件商品的增量支出", (4, 5)),
            ("今年國內生產毛額是多少", ()),
            ("如何計算所得稅", ()),
            ("價格下限會造成什麼現象", ()),
        ],
    ),
]


RELATIVE_HOLDOUT_SETS = [('chemistry',
  ['催化劑降低反應所需的活化能。', '氧化反應涉及電子的失去。', '還原反應涉及電子的獲得。', '溶液的酸鹼值低於七時通常呈酸性。', '電解利用電能驅動化學反應。'],
  [('什麼物質能加快反應而降低能量障礙', (0,)),
   ('比較氧化還原時電子轉移的方向', (1, 2)),
   ('酸性溶液的pH有何特徵', (3,)),
   ('如何透過電流促成化學變化', (4,)),
   ('氯化鈉的熔點是多少', ()),
   ('如何計算分子量', ())]),
 ('statistics',
  ['中位數將排序後的資料分成兩半。', '標準差衡量資料偏離平均數的程度。', '相關係數衡量兩變數的線性關聯程度。', '隨機抽樣可降低選樣偏誤。', '信賴區間反映估計值的不確定性。'],
  [('把數值由小到大排列後中間的位置代表什麼', (0,)),
   ('如何衡量觀測值圍繞算術平均的分散程度', (1,)),
   ('兩變量是否一起呈線性變動用什麼指標', (2,)),
   ('選取研究對象如何減少人為偏差', (3,)),
   ('比較描述估計不確定性與資料離散程度的概念', (1, 4)),
   ('如何計算卡方檢定的自由度', ()),
   ('如何建立神經網路', ())])]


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
    group.add_argument('--fresh', action='store_true')
    group.add_argument('--relative-holdout', action='store_true')
    args = parser.parse_args()
    samples, queries = (HELD_OUT_MATERIAL, HELD_OUT_QUERIES) if args.held_out else (MATERIAL, QUERIES)
    cases = [(query, (index,) if index < len(samples) else ())
             for index, query in enumerate(queries)]
    if args.extended:
        samples, cases = EXTENDED_MATERIAL, EXTENDED_CASES
    embed = LocalEmbedder(args.model_directory)
    if args.independent or args.fresh or args.relative_holdout:
        passed = total = 0
        sets = RELATIVE_HOLDOUT_SETS if args.relative_holdout else (FRESH_SETS if args.fresh else INDEPENDENT_SETS)
        for name, samples, cases in sets:
            print(name)
            passed += evaluate(samples, cases, embed)
            total += len(cases)
        print(f'{passed}/{total} total passed')
        return 0 if passed == total else 1
    return 0 if evaluate(samples, cases, embed) == len(cases) else 1


if __name__ == '__main__':
    raise SystemExit(main())
