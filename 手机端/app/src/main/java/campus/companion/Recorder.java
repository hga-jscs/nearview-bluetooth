package campus.companion;

import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;

/** 仅在前台按住期间采集。每个包为 320 个 16 位采样点，最后不足 20 ms 的包补零。 */
final class Recorder extends Thread {
    interface Levels {void update(int peak,int frames);}
    private final Mixed.Feed feed;
    private final Levels levels;
    private final Runnable atLimit;
    Recorder(Mixed.Feed feed,Levels levels,Runnable atLimit){
        super("CompanionMic");this.feed=feed;this.levels=levels;this.atLimit=atLimit;
    }
    @android.annotation.TargetApi(24)
    private static void observeTimestamp(AudioRecord input,Mixed.AudioOrigin clock){
        try{
            android.media.AudioTimestamp t=new android.media.AudioTimestamp();
            if(input.getTimestamp(t,android.media.AudioTimestamp.TIMEBASE_MONOTONIC)==AudioRecord.SUCCESS)
                clock.timestamp(t.nanoTime,t.framePosition,Mixed.now());
        }catch(RuntimeException ignored){} // 某些设备在录音期间不提供采样位置。
    }
    @Override public void run(){
        AudioRecord input=null;
        Mixed.AudioOrigin clock=new Mixed.AudioOrigin(feed.start);
        try{
            if(feed.cancelled||feed.release>=0){feed.fail("请按住按钮说话");return;}
            int mask=AudioFormat.CHANNEL_IN_MONO,encoding=AudioFormat.ENCODING_PCM_16BIT;
            int min=AudioRecord.getMinBufferSize(16000,mask,encoding);
            if(min<=0){feed.fail("麦克风不支持 16 kHz 采样");return;}
            input=new AudioRecord(MediaRecorder.AudioSource.MIC,16000,mask,encoding,Math.max(6400,2*min));
            if(input.getState()!=AudioRecord.STATE_INITIALIZED){feed.fail("麦克风初始化失败，请检查权限");return;}
            input.startRecording();
            feed.origin=Mixed.now();
            if(input.getRecordingState()!=AudioRecord.RECORDSTATE_RECORDING){feed.fail("麦克风被占用，请关闭其他录音应用");return;}
            int peak=0;
            while(feed.release<0&&!feed.cancelled){
                byte[] frame=new byte[640];int pos=0;
                while(pos<frame.length&&!feed.cancelled&&feed.release<0){
                    int n=input.read(frame,pos,frame.length-pos);
                    if(n<=0){feed.fail("录音中断，请重试");return;}
                    pos+=n;
                }
                if(pos==0||feed.cancelled)break;
                long captured=Mixed.now();
                if(feed.dialogue&&pos==640){
                    clock.read(captured,(feed.total+1)*320L);
                    if(android.os.Build.VERSION.SDK_INT>=24&&(feed.total<10||feed.total%25==0))
                        observeTimestamp(input,clock);
                }
                for(int i=0;i+1<pos;i+=2)peak=Math.max(peak,Math.abs((frame[i+1]<<8)|(frame[i]&255)));
                feed.pcm(frame,captured);
                if(feed.total%4==0){levels.update(peak,feed.total);peak=0;}
                if(feed.total>=750&&feed.release<0){feed.release();atLimit.run();}
            }
            if(!feed.cancelled&&feed.total<8)feed.fail("按住时间太短，请再试一次");
        }catch(RuntimeException e){feed.fail("无法使用麦克风，请检查录音权限");}
        finally{
            synchronized(feed){
                feed.release();
                if(feed.dialogue&&!feed.cancelled)clock.apply(feed);
                feed.end();
            }
            if(input!=null){
                try{input.stop();}catch(RuntimeException ignored){}
                input.release();
            }
        }
    }
}
