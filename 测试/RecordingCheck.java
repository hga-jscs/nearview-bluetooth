package campus.companion;

import android.graphics.Bitmap;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.os.Build;
import java.net.Socket;
import java.nio.file.*;
import java.util.Arrays;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/** 由 test_手机录音.py 编译。只替换设备接口，录音、编码、收发、队列使用手机端代码。 */
public final class RecordingCheck {
    static void check(boolean value,String message){
        if(!value)throw new AssertionError(message);
    }
    static void done(Thread worker)throws InterruptedException{
        worker.join(3000);
        check(!worker.isAlive(),worker.getName()+" 未结束");
    }
    static Mixed.Feed begin(boolean picture){
        Mixed.Feed f=new Mixed.Feed();
        f.live=f.dialogue=true;f.picture=picture;
        if(picture){f.width=240;f.height=320;f.frameAt=f.start-100000;}
        return f;
    }
    static Mixed.Times exchange(Link link,Mixed.Feed f)throws Exception{
        return new Mixed(link,f,null).run("voice","D","live",0,0,0,4096);
    }
    static void playback()throws Exception{
        AtomicInteger failures=new AtomicInteger();
        SegmentPlayer player=new SegmentPlayer(failures::incrementAndGet);
        byte[] old=new byte[12288],answer=new byte[3072];
        Arrays.fill(old,(byte)1);Arrays.fill(answer,(byte)2);
        player.start();player.offer(true,old);
        check(AudioTrack.started.await(2,TimeUnit.SECONDS),"播放未开始");
        player.offer(true,old);
        player.prioritize();player.offer(true,old);player.offer(false,answer);
        player.end();AudioTrack.resume.countDown();done(player);
        byte[] result=AudioTrack.data.toByteArray();
        check(result.length==2048+answer.length,"抢占后仍有旧进度");
        check(Arrays.equals(answer,Arrays.copyOfRange(result,2048,result.length)),"正文错序");
        check(AudioTrack.released==1&&failures.get()==0,"音轨未释放");
        SegmentPlayer stopped=new SegmentPlayer(failures::incrementAndGet);
        stopped.start();stopped.shutdown();stopped.offer(false,answer);done(stopped);
        check(AudioTrack.data.size()==result.length,"关闭后仍播放");
    }
    public static void main(String[] args)throws Exception{
        playback();
        Path folder=Paths.get(args[1]);
        AudioRecord.source=Files.readAllBytes(Paths.get(args[2]));
        Bitmap old=new Bitmap(folder.resolve("old.png").toString());old.delay=true;
        Bitmap a=new Bitmap(folder.resolve("A.png").toString());
        Bitmap b=new Bitmap(folder.resolve("B.png").toString());
        CameraBuffer camera=new CameraBuffer();
        AtomicInteger limits=new AtomicInteger();
        try(Socket sock=new Socket("127.0.0.1",Integer.parseInt(args[0]))){
            // 说话期间只有上行 PCM，满 15 秒松手后才开始收图像确认。
            sock.setTcpNoDelay(true);sock.setSoTimeout(30000);
            Link link=new Link(sock.getInputStream(),sock.getOutputStream());
            link.hello("{\"model\":\"Java 回环\",\"sdk\":22,\"android\":\"test\",\"routeChoice\":1,\"dialogue\":1}");
            link.route=0;
            // 卡住第一次编码，模拟上滑取消后上一题的 JPEG 迟到。
            Mixed.Feed aborted=begin(true);
            VoiceCapture first=new VoiceCapture(aborted,camera);
            first.sample(old,aborted.frameAt);first.start();
            check(Bitmap.entered.await(2,TimeUnit.SECONDS),"未进入图像编码");
            Recorder r1=new Recorder(aborted,(level,n)->{if(n==12)aborted.cancel();},limits::incrementAndGet);
            r1.start();
            check(!exchange(link,aborted).failure.isEmpty(),"取消无效");done(r1);
            link.ping();
            // 取消后立即重试。模拟有采样时间戳的系统，重复松手只结算一次。
            Build.VERSION.SDK_INT=24;
            Mixed.Feed manual=begin(false);
            Recorder r2=new Recorder(manual,(level,n)->{
                if(n==4)Bitmap.allow.countDown();
                if(n==12)manual.release();
            },limits::incrementAndGet);
            r2.start();Mixed.Times shortTurn=exchange(link,manual);done(r2);done(first);
            long released=manual.release;manual.release();
            check(manual.release==released&&aborted.jpeg==null&&manual.jpeg==null,"迟到结果串入新一轮");
            check(shortTurn.frames==12&&shortTurn.failure.isEmpty()&&limits.get()==0,"手动录音失败");
            link.ping();
            // 旧系统走读取时间回推。真实等待 750 个音频包，画面从 A 到 B 再回到 A。
            Build.VERSION.SDK_INT=22;
            Mixed.Feed limit=begin(true);
            VoiceCapture capture=new VoiceCapture(limit,camera);
            capture.sample(old,limit.start-1300000);capture.sample(a,limit.frameAt);capture.start();
            Recorder r3=new Recorder(limit,(level,n)->{
                if(n%12==0)capture.sample(n>=240&&n<504?b:a,Mixed.now());
            },()->{limits.incrementAndGet();limit.release();});
            r3.start();Mixed.Times full=exchange(link,limit);done(r3);done(capture);
            long end=limit.release;limit.release();
            check(limit.release==end&&limits.get()==1&&full.frames==750,"达到上限后重复结算");
            check(limit.shots==3&&full.failure.isEmpty(),"自动结束未正确传送三帧");
            check(camera.finished==2&&AudioRecord.opened==3&&AudioRecord.released==3,"录音或编码未完整退出");
            link.ping();
        }
    }
}
