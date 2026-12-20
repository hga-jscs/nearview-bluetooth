package campus.companion;
import java.io.*;
import java.util.*;

/** 桌面端用手机同一份环形缓冲和画面编码器输出可解码的 640 px 画面组。 */
public final class KeyframeStudy {
    static final long NOW=6000000;
    static int[] picture(int scene,int age){
        int frame=scene==1&&age==500?2:scene==2&&age>=1000?5:0;
        int[] rgb=CompressionTrial.source(1,frame);
        if(scene==3){
            int x0=60+age/10;
            for(int y=213;y<242;y++)for(int x=x0;x<x0+44;x++)rgb[480*y+x]=0xffffb320;
        }
        return rgb;
    }
    public static void main(String[] args)throws Exception{
        try(DataOutputStream out=new DataOutputStream(new BufferedOutputStream(System.out))){
            for(int count=2;count<=4;count++)for(int gap:new int[]{250,500,1000}){
                FrameSeries.Ring<Integer> ring=new FrameSeries.Ring<>();
                for(int age=4000;age>=0;age-=gap/2)ring.add(age,NOW-1000L*age);
                List<FrameSeries.Shot<Integer>> shots=ring.select(count,gap,NOW);
                if(shots.size()!=count)throw new AssertionError();
                long[] times=new long[count];
                for(int i=0;i<count;i++)times[i]=shots.get(i).at;
                for(int scene=0;scene<4;scene++){
                    final int current=scene;
                    for(int method=0;method<3;method++){
                        byte[] packet=FrameSeries.encode(640,times,NOW,gap,method,0,1,
                            i->picture(current,shots.get(i).image),CompressionCheck::jpeg);
                        out.writeInt(packet.length);out.write(packet);
                    }
                }
            }
        }
    }
}
