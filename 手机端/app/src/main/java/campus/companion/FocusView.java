package campus.companion;
import android.content.Context;
import android.graphics.*;
import android.view.View;

/** 取景框和实际采样的峰值。相机未开启时绘制镜头图标。 */
final class FocusView extends View {
    private final Paint brush=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float u;
    private final float[] peaks=new float[28];
    boolean live, recording;
    FocusView(Context c){super(c);u=getResources().getDisplayMetrics().density;}
    void add(int value){
        System.arraycopy(peaks,1,peaks,0,peaks.length-1);
        peaks[peaks.length-1]=(float)Math.sqrt(Math.min(1,value/14000f));invalidate();
    }
    void reset(){recording=false;java.util.Arrays.fill(peaks,0f);invalidate();}
    @Override protected void onDraw(Canvas c){
        float w=getWidth(),h=getHeight(),x=w/2,y=h/2;
        brush.setStyle(Paint.Style.STROKE);brush.setStrokeCap(Paint.Cap.ROUND);brush.setStrokeWidth(2*u);
        brush.setColor(0xff6de5d0);
        float a=Math.min(w/2-12*u, h*.375f-9*u),b=h/2-10*u;
        for(int i=-1;i<=1;i+=2)for(int j=-1;j<=1;j+=2){
            float l=x+a*i,t=y+b*j;
            c.drawLine(l,t,l-i*12*u,t,brush);c.drawLine(l,t,l,t-j*12*u,brush);
        }
        if(!live){
            y-=13*u;
            brush.setColor(0x448ca7ff);c.drawCircle(x,y,37*u,brush);
            brush.setColor(0xffc6d6ff);
            c.drawRoundRect(x-20*u,y-13*u,x+20*u,y+13*u,5*u,5*u,brush);
            c.drawCircle(x,y,8*u,brush);
            brush.setStyle(Paint.Style.FILL);brush.setColor(0xff6de5d0);c.drawCircle(x+13*u,y-7*u,2*u,brush);
            brush.setTextSize(13*u);brush.setTextAlign(Paint.Align.CENTER);brush.setColor(0xffedf3ff);
            c.drawText("相机已关闭",x,y+57*u,brush);
        }
        if(recording){
            brush.setStyle(Paint.Style.FILL);brush.setColor(0xde0c192c);
            c.drawRoundRect(x-84*u,h-52*u,x+84*u,h-10*u,16*u,16*u,brush);
            brush.setColor(0xff6de5d0);brush.setStrokeWidth(3*u);
            for(int i=0;i<peaks.length;i++){
                float xx=x+(i-13.5f)*5.3f*u,hh=(1+peaks[i]*13)*u;
                c.drawLine(xx,h-31*u-hh,xx,h-31*u+hh,brush);
            }
        }
    }
}
