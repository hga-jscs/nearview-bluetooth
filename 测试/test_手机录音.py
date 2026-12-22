"""用可控的采集、时钟与播放接口运行手机的实际线程，无需连接设备或联网。"""
import json
import shutil
import socket
import subprocess

import pytest
from PIL import Image

from 电脑端 import 混合传输
from 电脑端.传输 import serve
from 电脑端.语音交互 import Dialogue
from 电脑端.识图 import AnswerChoices
from 测试.test_语音交互 import ROOT, Brain, Speech


# 只在 pytest 的临时目录中生成。替代硬件调用，不编译进 APK。
DEVICES = {
    "android.annotation.TargetApi": "public @interface TargetApi {int value();}",
    "android.os.Build": "public class Build {public static class VERSION {public static int SDK_INT=22;}}",
    "android.media.AudioTimestamp": """
        public class AudioTimestamp {
            public static final int TIMEBASE_MONOTONIC=0;
            public long nanoTime,framePosition;
        }""",
    "android.media.AudioFormat": """
        public class AudioFormat {
            public static final int CHANNEL_IN_MONO=16,CHANNEL_OUT_MONO=4,ENCODING_PCM_16BIT=2;
        }""",
    "android.media.AudioManager": "public class AudioManager {public static final int STREAM_MUSIC=3;}",
    "android.media.MediaRecorder": """
        public class MediaRecorder {public static class AudioSource {public static final int MIC=1;}}""",
    "android.media.AudioRecord": """
        public class AudioRecord {
            public static final int STATE_INITIALIZED=1,RECORDSTATE_RECORDING=3,SUCCESS=0;
            public static int opened,released;
            public static byte[] source;
            private int bytes;
            private long begin;
            public AudioRecord(int kind,int hz,int mode,int encoding,int size){
                if(hz!=16000||encoding!=2||size<6400)throw new AssertionError();
                opened++;
            }
            public static int getMinBufferSize(int a,int b,int c){return 4096;}
            public int getState(){return STATE_INITIALIZED;}
            public int getRecordingState(){return RECORDSTATE_RECORDING;}
            public void startRecording(){begin=System.nanoTime();}
            public int read(byte[] b,int at,int size){
                // 故意拆分底层读取，要求上层仍须每包恰好 320 个采样。
                int n=Math.min(320,size);
                long wait=begin+(bytes+n)*31250L-System.nanoTime();
                try{if(wait>0)java.util.concurrent.TimeUnit.NANOSECONDS.sleep(wait);}
                catch(InterruptedException e){return -1;}
                for(int i=0;i<n;i++)b[at+i]=source[(bytes+i)%source.length];
                bytes+=n;return n;
            }
            public int getTimestamp(AudioTimestamp t,int clock){
                if(android.os.Build.VERSION.SDK_INT<24)throw new AssertionError("旧手机不能读取采样时间戳");
                t.nanoTime=begin+bytes*31250L;t.framePosition=bytes/2;return SUCCESS;
            }
            public void stop(){}
            public void release(){released++;}
        }""",
    "android.media.AudioTrack": """
        import java.util.concurrent.*;
        import java.io.ByteArrayOutputStream;
        public class AudioTrack {
            public static final int MODE_STREAM=1;
            public static final CountDownLatch started=new CountDownLatch(1),resume=new CountDownLatch(1);
            public static final ByteArrayOutputStream data=new ByteArrayOutputStream();
            public static int released;
            public AudioTrack(int kind,int hz,int mode,int format,int buffer,int stream){}
            public static int getMinBufferSize(int a,int b,int c){return 3200;}
            public void play(){}
            public int write(byte[] b,int from,int n){
                data.write(b,from,n);started.countDown();
                try{if(!resume.await(3,TimeUnit.SECONDS))throw new IllegalStateException();}
                catch(InterruptedException e){return -1;}
                return n;
            }
            public int getPlaybackHeadPosition(){return data.size()/2;}
            public void pause(){}
            public void flush(){}
            public void release(){released++;}
        }""",
    "android.graphics.Bitmap": """
        import java.awt.image.BufferedImage;
        import java.util.concurrent.*;
        import java.io.*;
        import javax.imageio.ImageIO;
        public class Bitmap {
            public enum CompressFormat { JPEG }
            public static CountDownLatch entered=new CountDownLatch(1),allow=new CountDownLatch(1);
            public boolean delay;
            private final BufferedImage pixels;
            public Bitmap(String path) throws IOException {pixels=ImageIO.read(new File(path));}
            private Bitmap(int w,int h){pixels=new BufferedImage(w,h,BufferedImage.TYPE_INT_RGB);}
            public static Bitmap createScaledBitmap(Bitmap b,int w,int h,boolean filter){
                Bitmap out=new Bitmap(w,h);
                java.awt.Graphics2D g=out.pixels.createGraphics();
                try{g.drawImage(b.pixels,0,0,w,h,null);}finally{g.dispose();}
                return out;
            }
            public void getPixels(int[] dst,int off,int stride,int x,int y,int w,int h){
                pixels.getRGB(x,y,w,h,dst,off,stride);
            }
            public void recycle(){pixels.flush();}
            public boolean compress(CompressFormat fmt,int quality,OutputStream out){
                try{
                    if(delay){entered.countDown();if(!allow.await(6,TimeUnit.SECONDS))return false;}
                    return ImageIO.write(pixels,"jpg",out);
                }catch(Exception e){return false;}
            }
        }""",
    "campus.companion.CameraBuffer": """
        final class CameraBuffer {
            int edge=320;
            volatile int finished;
            synchronized void finished(VoiceCapture worker){finished++;}
        }""",
}


@pytest.mark.skipif(not shutil.which("javac"), reason="需要 JDK")
def test_recording_lifecycle(tmp_path, monkeypatch):
    sources = []
    for name, body in DEVICES.items():
        package, simple = name.rsplit(".", 1)
        file = tmp_path / (simple + ".java")
        file.write_text(f"package {package};\n{body}", "utf8")
        sources.append(file)
    src = ROOT / "手机端/app/src/main/java/campus/companion"
    sources.extend(src / (name + ".java") for name in (
        "Link", "Mixed", "Recorder", "VoiceCapture", "VoiceFrames", "FrameSeries", "FrameEncoder", "SegmentPlayer"))
    sources.append(ROOT / "测试/RecordingCheck.java")
    subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(tmp_path), *map(str, sources)],
                   check=True, timeout=60)
    for name, color in (("A", (230, 0, 0)), ("B", (0, 118, 0)), ("old", (0, 0, 230))):
        Image.new("RGB", (240, 320), color).save(tmp_path / (name + ".png"))
    source = ROOT / "手机端/app/src/main/assets/q01.pcm"
    raw = source.read_bytes()
    recordings = []

    class CheckSamples(Speech):
        def finish(self):
            data = b"".join(iter(self.q.get_nowait, None))
            assert data == (raw * 4)[:len(data)]
            recordings.append(len(data))
            return super().finish()

    monkeypatch.setattr(混合传输, "Speech", CheckSamples)
    brain = Brain()
    events = []
    with socket.socket() as host:
        host.bind(("127.0.0.1", 0))
        host.listen(1)
        host.settimeout(12)
        proc = subprocess.Popen([
            "java", "-Djava.awt.headless=true", "-cp", str(tmp_path), "campus.companion.RecordingCheck",
            str(host.getsockname()[1]), str(tmp_path), str(source)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            with host.accept()[0] as conn:
                conn.settimeout(30)
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                serve(conn, tmp_path, brain.ask, lambda k, v: events.append((k, v)),
                      choices=AnswerChoices(brain), dialogue=Dialogue())
            out, err = proc.communicate(timeout=5)
            assert proc.returncode == 0, (out, err)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    rows = [v for k, v in events if k == "mixed"]
    assert [r["结果"] for r in rows] == ["取消", "通过", "通过"]
    assert recordings == [12 * 640, 750 * 640]
    assert [r["录音起点来源"] for r in rows[1:]] == ["采样时间戳", "读取时间回推"]
    assert rows[0]["图片字节"] == rows[1]["图片字节"] == 0
    assert rows[2]["音频字节"] == 480000 and 14900 <= rows[2]["说话毫秒"] <= 17000
    photo = [v[0] for k, v in events if k == "photo" and v[0] is not None]
    assert len(photo) == 1
    group = photo[0]
    assert len(group.frames) == 3 and group.times[0] < group.origin < group.times[1] < group.times[2] <= group.release
    pixels = [image.getpixel((120, 160)) for image in group.frames]
    assert [rgb.index(max(rgb)) for rgb in pixels] == [0, 1, 0]
    assert json.loads((tmp_path / "设备.json").read_text("utf8"))["model"] == "Java 回环"
