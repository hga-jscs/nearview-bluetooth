"""只调整本地视觉模型的输入布局，原始帧、链路和任务附件保持不变。"""
import re


def asks_about_change(question):
    text = re.sub(r"\s+", "", question)
    return bool(re.search(r"闪过|闪现|一闪而过|短暂出现|(?:中途|中间)(?:曾经|曾)?出现", text)
                and not re.search(r"现在|当前|最[初后]|开头|结尾|先后|依次|顺序|第.{1,3}[帧张]|几次|多少次|几个|多少个|多久|几秒|每[一张帧]|分别|之前|之后", text))


def locate(frames, stats=None):
    """首尾相近且中间只有一段明显变化时返回帧下标。可另记分数供复核。"""
    import cv2
    import numpy as np

    if not 3 <= len(frames) <= 10 or any(f.shape != frames[0].shape for f in frames):
        return None
    small = [cv2.resize(f, (96, 128), interpolation=cv2.INTER_AREA) for f in frames]

    def distance(a, b):
        # 先在缩略图中央寻找平移对应，再比较颜色。忽略屏幕边缘及小幅整体曝光变化。
        roi = a[16:112, 12:84]
        match = cv2.matchTemplate(b[8:120, 6:90], roi, cv2.TM_SQDIFF)
        x, y = cv2.minMaxLoc(match)[2]
        delta = roi.astype(np.int16) - b[y+8:y+104, x+6:x+78].astype(np.int16)
        delta -= np.clip(np.median(delta, axis=(0, 1)), -24, 24).astype(np.int16)
        return float(np.maximum(0, np.abs(delta) - 10).mean())

    baseline = distance(small[0], small[-1])
    scores = [0.] + [min(distance(f, small[0]), distance(f, small[-1])) for f in small[1:-1]] + [0.]
    if stats is not None:
        stats.update({"首尾差异":round(baseline, 2), "各帧变化分数":[round(x, 2) for x in scores]})
    best = int(np.argmax(scores))
    if baseline > 14 or scores[best] < max(5., baseline * 1.7 + 2):
        return None
    candidates = [i for i, value in enumerate(scores) if value >= max(4., scores[best] * .55)]
    if candidates[-1] - candidates[0] + 1 != len(candidates):
        return None  # 不把多次不同事件压成一次
    if any(distance(small[i], small[best]) > max(5., scores[best] * .45) for i in candidates):
        return None
    if cv2.cvtColor(small[best], cv2.COLOR_BGR2GRAY).std() < 10:
        return None  # 纯色遮挡或整屏曝光突变，保留原有多帧方式
    return best


def overview(frames, index):
    """上方保留变化帧，下方依时间顺序展示所有缩略图，绿框标明放大帧。"""
    import cv2
    import numpy as np

    height, width = frames[index].shape[:2]
    edges = [round(i * width / len(frames)) for i in range(len(frames) + 1)]
    h = round(height / len(frames))
    strip = np.hstack([cv2.resize(f, (edges[i+1] - edges[i], h), interpolation=cv2.INTER_AREA)
                       for i, f in enumerate(frames)])
    cv2.rectangle(strip, (edges[index]+1, 1), (edges[index+1]-2, h-2), (38, 156, 19), 3)
    return np.vstack((frames[index], np.full((6, width, 3), 240, np.uint8), strip))
