# -*- coding: utf-8 -*-
"""scene.py —— 场景识别（Places365，小模型，可选组件）。

模型：ResNet18-Places365 → ONNX 动态 int8（约 11MB，365 类场景）
标签：models/places365_categories.txt（官方 365 类）
中英对照：内置常用场景表，其余回落英文（不硬翻、不编）。

定位：给「这是什么地方」一个可核验的猜测，**不是事实**：
  · 输出带置信度，低于阈值如实说「不确定」；
  · 只用于描述/交互，不写事实账；
  · 模型缺失 → `available()` 为假，调用方跳过（不拖垮感知链）。
"""
import os
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(os.path.dirname(_HERE), "models")
MODEL = os.path.join(MODEL_DIR, "places365_int8.onnx")
CATS = os.path.join(MODEL_DIR, "places365_categories.txt")

SESSION = None
_CATS = None
MIN_CONF = Fraction(1, 5)      # 低于 0.2 视为说不准

# 常用场景中英对照（不追求覆盖 365 类，够日常用）
ZH = {
    "airport_terminal": "机场", "airplane_cabin": "机舱", "alley": "小巷",
    "amusement_park": "游乐园", "apartment_building": "公寓楼", "aquarium": "水族馆",
    "art_gallery": "美术馆", "attic": "阁楼", "auditorium": "礼堂",
    "bakery": "面包店", "balcony": "阳台", "bank": "银行", "bar": "酒吧",
    "basement": "地下室", "bathroom": "浴室", "beach": "海滩",
    "bedroom": "卧室", "bookstore": "书店", "bridge": "桥",
    "bus_station": "公交站", "cafeteria": "自助餐厅", "campsite": "营地",
    "castle": "城堡", "classroom": "教室", "closet": "衣帽间",
    "clothing_store": "服装店", "coffee_shop": "咖啡店", "computer_room": "机房",
    "conference_center": "会议中心", "construction_site": "工地",
    "convenience_store": "便利店", "corridor": "走廊", "courtyard": "庭院",
    "desert": "沙漠", "dining_room": "餐厅", "dorm_room": "宿舍",
    "driveway": "车道", "drugstore": "药店", "elevator": "电梯",
    "fastfood_restaurant": "快餐店", "field": "田野", "fire_station": "消防站",
    "florist_shop": "花店", "forest": "森林", "garage": "车库",
    "garden": "花园", "gas_station": "加油站", "gym": "健身房",
    "harbor": "港口", "hospital": "医院", "hotel_room": "酒店房间",
    "house": "住宅", "ice_cream_parlor": "冰淇淋店", "industrial_area": "工业区",
    "jail": "监狱", "kitchen": "厨房", "laboratory": "实验室",
    "lake": "湖", "laundry_room": "洗衣房", "library": "图书馆",
    "living_room": "客厅", "lobby": "大堂", "locker_room": "更衣室",
    "market": "市场", "mountain": "山", "museum": "博物馆",
    "nursery": "托儿所", "office": "办公室", "office_building": "写字楼",
    "parking_lot": "停车场", "pharmacy": "药房", "playground": "操场",
    "plaza": "广场", "pond": "池塘", "pool": "泳池",
    "restaurant": "餐厅", "river": "河流", "roof": "屋顶",
    "runway": "跑道", "school": "学校", "shop": "商店",
    "shopping_mall": "商场", "stadium": "体育场", "stage": "舞台",
    "street": "街道", "subway": "地铁", "supermarket": "超市",
    "swimming_pool": "游泳池", "temple": "寺庙", "train_station": "火车站",
    "university": "大学", "valley": "山谷", "warehouse": "仓库",
    "waterfall": "瀑布", "yard": "院子", "zoo": "动物园",
    "highway": "高速公路", "road": "公路", "crosswalk": "人行横道",
    "sky": "天空", "slum": "棚户区", "rice_paddy": "稻田",
    "kitchenette": "小厨房", "home_office": "家庭办公室", "porch": "门廊",
    "patio": "露台", "pub": "酒馆", "television_room": "电视房",
    "waiting_room": "候车室", "wet_bar": "吧台", "windmill": "风车",
}


def available():
    return os.path.exists(MODEL) and os.path.exists(CATS)


def categories():
    global _CATS
    if _CATS is None:
        names = []
        with open(CATS, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                path = line.split()[0]
                name = path.split("/")[-1]
                names.append(name)
        _CATS = names
    return _CATS


def _session():
    global SESSION
    if SESSION is None:
        import onnxruntime as ort
        SESSION = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
    return SESSION


def _blob(img_bgr):
    import cv2
    import numpy as np
    # Places365 标准预处理：短边 256 → 中心 224，ImageNet 均值方差
    h, w = img_bgr.shape[:2]
    scale = 256.0 / min(h, w)
    img = cv2.resize(img_bgr, (max(224, int(w * scale)), max(224, int(h * scale))))
    h, w = img.shape[:2]
    y0, x0 = (h - 224) // 2, (w - 224) // 2
    img = img[y0:y0 + 224, x0:x0 + 224]
    x = img[:, :, ::-1].astype("float32") / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype="float32")
    std = np.array([0.229, 0.224, 0.225], dtype="float32")
    x = (x - mean) / std
    return x.transpose(2, 0, 1)[None]


def classify(img_bgr, topk=3):
    """→ {"label_zh","label_en","confidence","top":[...],"certain":bool}"""
    import numpy as np
    if not available():
        return None
    s = _session()
    logits = s.run(None, {s.get_inputs()[0].name: _blob(img_bgr)})[0][0]
    e = np.exp(logits - logits.max())
    p = e / e.sum()
    idx = np.argsort(-p)[:topk]
    names = categories()
    top = []
    for i in idx:
        en = names[int(i)]
        top.append({"en": en, "zh": ZH.get(en, en.replace("_", " ")),
                    "p": str(Fraction(float(p[i])).limit_denominator(1000))})
    best = top[0]
    conf = Fraction(best["p"])
    return {"label_zh": best["zh"], "label_en": best["en"],
            "confidence": str(conf), "certain": conf >= MIN_CONF, "top": top}


def demonstrate():
    print("== 场景识别（Places365 int8）：五题（判据考前冻结） ==")
    ok = []
    ok.append(available())
    print(f"① 模型 → {'在' if available() else '缺：' + MODEL}")
    if available():
        import cv2
        paths = [os.path.join(MODEL_DIR, "nanodet_repo", "demo_mnn", "imgs", "000252.jpg"),
                 os.path.join(MODEL_DIR, "nanodet_repo", "demo_ncnn", "benchmark.jpg")]
        got = None
        for p in paths:
            if os.path.exists(p):
                img = cv2.imread(p)
                got = classify(img)
                if got:
                    break
        ok.append(bool(got) and len(got["top"]) == 3)
        print(f"② 真实图 → {got['label_zh']}（{got['label_en']}）"
              f" 置信 {float(Fraction(got['confidence'])):.2f}" if got else
              "② 真实图 → 无可用样本")
        ok.append(got is not None and Fraction(got["confidence"]) >= 0)
        print(f"③ 置信度 → {got['confidence'] if got else '-'}")
        ok.append(got is not None and isinstance(got["certain"], bool))
        print(f"④ 是否确定 → {got['certain'] if got else '-'}")
        ok.append(len(categories()) == 365)
        print(f"⑤ 类别表 → {len(categories())} 类")
    else:
        print("跳过（模型缺失）")
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
