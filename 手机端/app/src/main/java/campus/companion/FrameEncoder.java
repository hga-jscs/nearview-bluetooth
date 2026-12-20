package campus.companion;

import java.io.*;
import java.util.Arrays;

/** 每组只依赖最近的整图，不串联有损补丁。旧实验仍以 480×640 编码。 */
final class FrameEncoder {
    private final int WIDTH, HEIGHT, TILE;
    private static final int COLS=15, COUNT=300;
    private static final FrameEncoder DEFAULT=new FrameEncoder(640);
    FrameEncoder(int edge){
        if(edge!=320&&edge!=640&&edge!=960)throw new IllegalArgumentException("分辨率不支持");
        WIDTH=edge*3/4;HEIGHT=edge;TILE=edge/20;
    }
    static final int JPEG=0, BACKGROUND=1, ADAPTIVE=2;
    static final int KEY=0, REUSE=1, BOX=2, TILES=3;
    static final int MAGIC=0x4e564631; // NVF1
    static final int REFRESH=15;
    static final String[] METHODS={"整图 JPEG","背景复用","自适应"};
    static final String[] TYPES={"整图","复用","局部","分块"};

    interface Jpeg {byte[] encode(int[] rgb,int w,int h) throws IOException;}
    static final class Reference {
        final int id,method;
        final int[] pixels;
        final long created=System.nanoTime();
        Reference(int id,int method,int[] pixels){this.id=id;this.method=method;this.pixels=pixels;}
        boolean fresh(){return System.nanoTime()-created<30000000000L;}
    }
    static final class Packet {
        final byte[] bytes;
        final Reference reference;
        final int type;
        Packet(byte[] bytes,Reference ref,int type){this.bytes=bytes;reference=ref;this.type=type;}
    }
    private int difference(int a,int b){
        return Math.max(Math.abs((a&255)-(b&255)),Math.max(
            Math.abs(((a>>8)&255)-((b>>8)&255)),Math.abs(((a>>16)&255)-((b>>16)&255))));
    }
    private int offset(int x,int y,int dx,int dy){
        return Math.max(0,Math.min(y-dy,HEIGHT-1))*WIDTH+Math.max(0,Math.min(x-dx,WIDTH-1));
    }
    private int[] changed(int[] frame,int[] base,int dx,int dy,boolean detail){
        int[] ids=new int[COUNT];int n=0;
        for(int tile=0;tile<COUNT;tile++){
            int x0=tile%COLS*TILE,y0=tile/COLS*TILE,total=0,edges=0,fine=0;
            int step=detail?1:2;
            for(int y=y0;y<y0+TILE;y+=step)for(int x=x0;x<x0+TILE;x+=step){
                int d=difference(frame[y*WIDTH+x],base[offset(x,y,dx,dy)]);
                total+=d;
                if(d>=40)edges++;
                if(d>=90)fine++;
            }
            int area=TILE*TILE/(step*step);
            if(total>=12*area || edges*100>=4*area || (detail&&fine>=3))ids[n++]=tile;
        }
        return Arrays.copyOf(ids,n);
    }
    // 在 8 像素网格上搜索 ±2 像素轻微抖动。改善不足时保留原坐标。
    private int cost(int[] now,int[] old,int dx,int dy){
        int sum=0;
        for(int y=4;y<HEIGHT-4;y+=8)for(int x=4;x<WIDTH-4;x+=8){
            int a=now[y*WIDTH+x],b=old[(y-dy)*WIDTH+x-dx];
            sum+=Math.min(32,Math.abs(((a>>8)&255)-((b>>8)&255)));
        }
        return sum;
    }
    private byte[] pack(int method,int type,int id,int base,int dx,int dy,int[] fields,byte[] image)throws IOException{
        ByteArrayOutputStream buffer=new ByteArrayOutputStream(18+fields.length*2+image.length);
        DataOutputStream out=new DataOutputStream(buffer);
        out.writeInt(MAGIC);out.writeByte(method);out.writeByte(type);
        out.writeInt(id);out.writeInt(base);out.writeByte(dx);out.writeByte(dy);out.writeShort(fields.length);
        for(int v:fields)out.writeShort(v);
        out.write(image);return buffer.toByteArray();
    }
    private int[] rect(int[] ids){
        int left=WIDTH,top=HEIGHT,right=0,bottom=0;
        for(int tile:ids){
            int x=tile%COLS*TILE,y=tile/COLS*TILE;
            left=Math.min(left,x);top=Math.min(top,y);
            right=Math.max(right,x+TILE);bottom=Math.max(bottom,y+TILE);
        }
        return new int[]{left,top,right-left,bottom-top};
    }
    private void copy(int[] src,int x,int y,int[] dst,int stride,int ox,int oy,int w,int h){
        for(int r=0;r<h;r++)System.arraycopy(src,(y+r)*WIDTH+x,dst,(oy+r)*stride+ox,w);
    }
    static Packet encode(int[] pixels,int method,int id,Reference ref,Jpeg jpeg)throws IOException{
        return DEFAULT.frame(pixels,method,id,ref,jpeg);
    }
    Packet frame(int[] pixels,int method,int id,Reference ref,Jpeg jpeg)throws IOException{
        if(id<=0||method<0||method>2||pixels.length!=WIDTH*HEIGHT)throw new IOException("编码参数错误");
        if(method==JPEG)return new Packet(jpeg.encode(pixels,WIDTH,HEIGHT),null,KEY);
        byte[] full=null;
        boolean adaptive=method==ADAPTIVE;
        if(ref!=null&&ref.pixels.length==pixels.length&&ref.method==method&&id>ref.id&&id-ref.id<REFRESH){
            int dx=0,dy=0;
            int[] ids=changed(pixels,ref.pixels,0,0,adaptive);
            if(adaptive&&ids.length>COUNT/4){
                int origin=cost(pixels,ref.pixels,0,0),best=origin;
                for(int y=-2;y<=2;y++)for(int x=-2;x<=2;x++){
                    int c=cost(pixels,ref.pixels,x,y);
                    if(c<best){best=c;dx=x;dy=y;}
                }
                if((dx!=0||dy!=0)&&best*100<=origin*65)
                    ids=changed(pixels,ref.pixels,dx,dy,true);
                else {dx=0;dy=0;}
            }
            if(ids.length==0)return new Packet(pack(method,REUSE,id,ref.id,dx,dy,ids,new byte[0]),ref,REUSE);
            int[] box=rect(ids);
            int boxTiles=box[2]*box[3]/(TILE*TILE);
            boolean sparse=adaptive&&ids.length*3<boxTiles*2;
            if((sparse?ids.length:boxTiles)*100<55*COUNT){
                int w=box[2],h=box[3],type=BOX;
                int[] data,fields=box;
                if(sparse){
                    int columns=Math.min(10,ids.length);
                    w=columns*TILE;h=((ids.length+columns-1)/columns)*TILE;
                    data=new int[w*h];Arrays.fill(data,0xff000000);
                    for(int i=0;i<ids.length;i++)copy(pixels,ids[i]%COLS*TILE,ids[i]/COLS*TILE,
                        data,w,i%columns*TILE,i/columns*TILE,TILE,TILE);
                    type=TILES;fields=ids;
                }else{
                    data=new int[w*h];copy(pixels,box[0],box[1],data,w,0,0,w,h);
                }
                byte[] delta=pack(method,type,id,ref.id,dx,dy,fields,jpeg.encode(data,w,h));
                if(adaptive){
                    full=jpeg.encode(pixels,WIDTH,HEIGHT);
                    if(delta.length<full.length+18)return new Packet(delta,ref,type);
                }else return new Packet(delta,ref,type);
            }
        }
        if(full==null)full=jpeg.encode(pixels,WIDTH,HEIGHT);
        return new Packet(pack(method,KEY,id,0,0,0,new int[0],full),new Reference(id,method,pixels),KEY);
    }
}
