package campus.companion;

import java.io.IOException;
import java.nio.ByteBuffer;

/** Android 位图转 BT.601 有限范围 YUV420。每四个像素共用平均色度。 */
final class VideoPixels {
    static void convert(int[] rgb,int w,int h,byte[] dest,boolean interleaved){
        int u=w*h,v=u+(interleaved?1:u/4),step=interleaved?2:1;
        for(int y=0;y<h;y+=2)for(int x=0;x<w;x+=2){
            int r=0,g=0,b=0;
            for(int dy=0;dy<2;dy++)for(int dx=0;dx<2;dx++){
                int i=(y+dy)*w+x+dx,p=rgb[i],red=(p>>16)&255,green=(p>>8)&255,blue=p&255;
                dest[i]=(byte)(16+((66*red+129*green+25*blue+128)>>8));
                r+=red;g+=green;b+=blue;
            }
            dest[u]=(byte)(128+((-38*r-74*g+112*b+512)>>10));
            dest[v]=(byte)(128+((112*r-94*g-18*b+512)>>10));
            u+=step;v+=step;
        }
    }
    static byte[] annexB(ByteBuffer buf)throws IOException{
        byte[] bytes=new byte[buf.remaining()];buf.get(bytes);
        if(bytes.length>=4&&bytes[0]==0&&bytes[1]==0&&(bytes[2]==1||bytes[2]==0&&bytes[3]==1))return bytes;
        ByteBuffer src=ByteBuffer.wrap(bytes);
        while(src.hasRemaining()){
            if(src.remaining()<4)throw new IOException("视频帧不完整");
            int size=src.getInt();
            if(size<=0||size>src.remaining())throw new IOException("视频帧长度错误");
            src.putInt(src.position()-4,1);src.position(src.position()+size);
        }
        return bytes;
    }
}
