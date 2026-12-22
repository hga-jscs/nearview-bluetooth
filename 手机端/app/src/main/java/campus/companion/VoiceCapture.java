package campus.companion;

import android.graphics.Bitmap;
import java.io.*;

/** 每轮拥有自己的候选和编码线程。预览位图也由历史环形缓存持有，只释放自建缩略图。 */
final class VoiceCapture extends Thread {
    private final Mixed.Feed feed;
    private final int edge;
    private final CameraBuffer camera;
    // 旧机上 JPEG 编码可能赶不上预览，首帧单独锁定，其余待编码帧只保留最新的一张。
    private FrameSeries.Shot<Bitmap> opening,pending;
    private boolean closed,started;
    VoiceCapture(Mixed.Feed f,CameraBuffer c){
        super("VoiceKeyframes");feed=f;edge=c.edge;camera=c;
    }
    synchronized void sample(Bitmap b,long at){
        if(closed||feed.cancelled||feed.release>=0||at<feed.start-1200000L)return;
        FrameSeries.Shot<Bitmap> shot=new FrameSeries.Shot<>(b,at);
        if(!started){opening=shot;started=true;}
        else pending=shot;
        notifyAll();
    }
    private static VoiceFrames.Candidate compress(FrameSeries.Shot<Bitmap> shot)throws IOException{
        int w=VoiceFrames.W,h=VoiceFrames.H;
        int[] g=new int[w*h];
        Bitmap small=Bitmap.createScaledBitmap(shot.image,w,h,true);
        try{small.getPixels(g,0,w,0,0,w,h);}
        finally{if(small!=shot.image)small.recycle();}
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        if(!shot.image.compress(Bitmap.CompressFormat.JPEG,78,out))throw new IOException("语音画面压缩失败");
        return VoiceFrames.Candidate.fromRgb(shot.at,g,out.toByteArray());
    }
    @Override public void run(){
        VoiceFrames frames=new VoiceFrames();
        try{
            while(!feed.cancelled){
                FrameSeries.Shot<Bitmap> shot;
                synchronized(this){
                    while(opening==null&&pending==null&&!feed.cancelled&&feed.release<0)wait(40);
                    if(opening!=null){shot=opening;opening=null;}
                    else{shot=pending;pending=null;}
                    if(shot==null)break;
                }
                if(feed.cancelled)return;
                if(feed.release<0||shot.at<=feed.release)frames.add(compress(shot));
            }
            synchronized(feed){
                while(!feed.finished&&!feed.cancelled)feed.wait(100);
            }
            if(feed.cancelled)return;
            byte[] group=frames.pack(edge,feed.start,feed.origin,feed.release);
            feed.shots=frames.select().size();
            feed.image(group);
        }catch(IOException|RuntimeException ex){feed.fail("没有可用的取景画面，请重新提问或关闭附图");}
        catch(InterruptedException ex){interrupt();feed.cancel();}
        finally{
            synchronized(this){closed=true;opening=pending=null;}
            camera.finished(this);
        }
    }
}
