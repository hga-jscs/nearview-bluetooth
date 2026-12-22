from importlib.util import find_spec

import numpy as np
import pytest
from PIL import Image

from 电脑端.画面重建 import Rebuilt
from 电脑端.短暂变化 import asks_about_change, locate
from 电脑端.识图 import Vision

needs_opencv = pytest.mark.skipif(
    find_spec("cv2") is None, reason="变化帧图像处理需要 OpenCV，安装本地推理依赖后可测"
)


def shape(column):
    frame = np.full((320, 240, 3), 220, np.uint8)
    frame[55:260, column:column + 42] = (20, 33, 60)
    return frame


@needs_opencv
@pytest.mark.parametrize("sequence", ["aba", "abbaa", "aaaba", "aaaaaaabba"])
def test_one_change(sequence):
    frames = [shape(48 if c == "a" else 138) for c in sequence]
    assert sequence[locate(frames)] == "b"


@needs_opencv
def test_no_single_event():
    a, b, c = map(shape, [35, 102, 163])
    jitter = np.roll(a, (4, -6), axis=(0, 1)) + 9
    for frames in ([a, a], [a, a, a], [a, jitter, a], [a, b, b], [a, b, a, b, a],
                   [a, b, c, a], [a, np.zeros_like(a), a]):
        assert locate(frames) is None


def test_query_scope():
    assert asks_about_change("刚才短暂出现了什么？")
    for question in ("数字是几", "这是什么数字？", "现在什么颜色？", "它闪过几次？", "闪过的数字依次是？",
                     "先后闪过什么？", "闪过之后是什么？", "第3帧闪过什么？"):
        assert not asks_about_change(question)


@needs_opencv
def test_local_layout_and_fallback():
    calls = []

    class Capture:
        device = "测试"

        def ask(self, frames, prompt, limit):
            calls.append((frames, prompt))
            yield "收到"

    vision = Vision()
    vision.model = Capture()
    question = "中间闪过的数字是几？只回答数字"
    original = [shape(x) for x in [35, 35, 155, 35, 35]]
    photo = Rebuilt(b"")
    photo.frames = list(map(Image.fromarray, original))
    photo.times = [1, 490001, 1000001, 1505001, 2000001]
    for tag, prompt in [("预热", question), ("对照", question), ("现场", "最后一张是什么？"), ("现场", "数字是几")]:
        photo.meta = {"标记": tag}
        assert list(vision.ask(photo, prompt)) == ["收到"]
        assert len(calls[-1][0]) == 5 and "放大帧序号" not in photo.meta
    photo.meta = {"标记": "现场"}
    assert list(vision.ask(photo, question)) == ["收到"]
    images, prompt = calls[-1]
    assert len(images) == 1 and images[0].shape == (390, 240, 3)
    assert photo.meta["放大帧序号"] == 3
    assert np.array_equal(images[0][:320], original[2][:, :, ::-1])
    assert "[-2000, -1510, -1000, -495, 0]" in prompt and prompt.endswith(question)
    assert all(np.array_equal(a, b) for a, b in zip(photo.frames, original))
    photo.frames = [photo.frames[0]] * 5
    photo.meta = {"标记": "现场"}
    list(vision.ask(photo, question))
    assert len(calls[-1][0]) == 5 and "放大帧序号" not in photo.meta
    assert photo.meta["各帧变化分数"] == [0.] * 5
