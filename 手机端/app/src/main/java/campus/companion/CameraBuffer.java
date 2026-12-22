package campus.companion;

import android.app.Activity;
import android.graphics.Bitmap;
import android.graphics.SurfaceTexture;
import android.hardware.Camera;
import android.os.Handler;
import android.os.Looper;
import android.view.TextureView;
import java.util.List;

/** 按需启动相机，循环保留带采样时间的预览帧，不写入相册。 */
@SuppressWarnings("deprecation")
final class CameraBuffer implements TextureView.SurfaceTextureListener {
    interface Events {
        void issue(String message);
    }
    private final Activity activity;
    private final Events events;
    private final TextureView view;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private Bitmap last;
    private VoiceCapture capture;
    void begin(Mixed.Feed feed){
        VoiceCapture session=new VoiceCapture(feed,this);
        capture=session;
        if(last!=null)session.sample(last,frameAt);
        nextSample=0;ui.removeCallbacks(sample);ui.post(sample);
        session.start();
    }
    void finished(VoiceCapture worker){ui.post(()->{if(capture==worker)capture=null;});}
    long frameAt;
    int edge=640, gap=500, previewWidth;
    final FrameSeries.Ring<Bitmap> ring=new FrameSeries.Ring<>();
    private long nextSample;
    private int count=3;
    void reset(){ring.frames.clear();last=null;frameAt=nextSample=0;}
    void configure(int length,int step,int number){
        if(edge!=length||gap!=step||count!=number){edge=length;gap=step;count=number;reset();}
    }
    private Camera camera;
    private boolean enabled,ready;
    CameraBuffer(Activity activity,TextureView view,Events events) {
        this.activity=activity; this.view=view; this.events=events;
        view.setSurfaceTextureListener(this);
    }

    private final Runnable sample=new Runnable() {
        @Override public void run() {
            if(camera==null || !enabled) return;
            // 十帧时按绝对时刻采样，避免积累截图耗时，最多只留十张位图。
            long period=capture!=null?180000L:count==10?gap*1000L:gap*500L;
            if(ready && view.isAvailable() && Mixed.now()>=nextSample) {
                ready=false;
                long at=Mixed.now();
                Bitmap frame=view.getBitmap(edge*3/4,edge);
                if(frame!=null){
                    last=frame;frameAt=at;ring.add(frame,at);
                    if(capture!=null)capture.sample(frame,at);
                    nextSample=(nextSample==0||at-nextSample>period/3?at:nextSample)+period;
                }
            }
            ui.postDelayed(this,Math.max(20,(nextSample-Mixed.now()+999)/1000));
        }
    };
    Bitmap latest() {return last;}

    void start() {
        enabled=true;
        if(view.isAvailable()) open(view.getSurfaceTexture());
    }
    void stop() { enabled=false; release(); }
    private void release() {
        ui.removeCallbacks(sample);reset();ready=false;
        if(camera!=null) {
            try {camera.stopPreview();} catch(Exception ignored) {}
            camera.release(); camera=null;
        }
    }
    private void open(SurfaceTexture texture) {
        if(!enabled || camera!=null) return;
        try {
            int device=0;
            Camera.CameraInfo info=new Camera.CameraInfo();
            for(int n=0;n<Camera.getNumberOfCameras();n++) {
                Camera.getCameraInfo(n,info);
                if(info.facing==Camera.CameraInfo.CAMERA_FACING_BACK) {device=n;break;}
            }
            Camera.getCameraInfo(device,info);
            camera=Camera.open(device);
            Camera.Parameters p=camera.getParameters();
            Camera.Size best=null;
            double score=Double.MAX_VALUE;
            for(Camera.Size s:p.getSupportedPreviewSizes()) {
                double cost=Math.abs(s.width*1.0/s.height-4.0/3)*2000+Math.abs(s.width-960)+(s.width<960?500:0);
                if(cost<score) {best=s;score=cost;}
            }
            if(best!=null) p.setPreviewSize(best.width,best.height);
            List<String> focus=p.getSupportedFocusModes();
            if(focus!=null && focus.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(p);
            previewWidth=camera.getParameters().getPreviewSize().width;
            int degrees=activity.getWindowManager().getDefaultDisplay().getRotation()*90;
            int angle=(info.orientation-degrees+360)%360;
            if(info.facing==Camera.CameraInfo.CAMERA_FACING_FRONT) angle=(360-(info.orientation+degrees)%360)%360;
            camera.setDisplayOrientation(angle);
            camera.setPreviewTexture(texture);
            camera.startPreview();
            ui.postDelayed(sample,200);
        } catch(Exception err) {
            release();
            events.issue("相机启动失败，请检查权限或关闭其他相机应用");
        }
    }
    @Override public void onSurfaceTextureAvailable(SurfaceTexture s,int w,int h) {open(s);}
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture s) {release();return true;}
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture s,int w,int h) {}
    @Override public void onSurfaceTextureUpdated(SurfaceTexture s) {ready=true;}
}
