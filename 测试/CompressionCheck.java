package campus.companion;
import java.awt.image.BufferedImage;
import java.io.*;
import java.net.*;
import javax.imageio.*;
import javax.imageio.stream.MemoryCacheImageOutputStream;

public final class CompressionCheck {
    private static byte[] jpeg(int[] rgb,int w,int h)throws IOException{
        BufferedImage image=new BufferedImage(w,h,BufferedImage.TYPE_INT_RGB);
        image.setRGB(0,0,w,h,rgb,0,w);
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        ImageWriter writer=ImageIO.getImageWritersByFormatName("jpeg").next();
        try(MemoryCacheImageOutputStream dest=new MemoryCacheImageOutputStream(out)){
            ImageWriteParam knobs=writer.getDefaultWriteParam();
            knobs.setCompressionMode(ImageWriteParam.MODE_EXPLICIT);
            knobs.setCompressionQuality(.70f);
            writer.setOutput(dest);
            writer.write(null,new IIOImage(image,null,null),knobs);
        }finally{writer.dispose();}
        return out.toByteArray();
    }
    private static void sequences()throws IOException{
        DataInputStream in=new DataInputStream(new BufferedInputStream(System.in));
        DataOutputStream out=new DataOutputStream(new BufferedOutputStream(System.out));
        int groups=in.readInt();
        for(int g=0;g<groups;g++){
            FrameEncoder.Reference[] base=new FrameEncoder.Reference[3];
            int count=in.readInt();
            for(int i=0;i<count;i++){
                int[] pixels=new int[480*640];
                for(int j=0;j<pixels.length;j++)
                    pixels[j]=0xff000000|(in.readUnsignedByte()<<16)|(in.readUnsignedByte()<<8)|in.readUnsignedByte();
                for(int m=0;m<3;m++){
                    FrameEncoder.Packet packet=FrameEncoder.encode(pixels,m,i+1,base[m],CompressionCheck::jpeg);
                    out.writeInt(packet.bytes.length);out.write(packet.bytes);
                    base[m]=packet.reference;
                }
            }
        }
        out.flush();
    }
    public static void main(String[] args)throws Exception{
        if(args[0].equals("sequences")){sequences();return;}
        try(Socket sock=new Socket("127.0.0.1",Integer.parseInt(args[0]))){
            sock.setTcpNoDelay(true);sock.setSoTimeout(30000);
            Link link=new Link(sock.getInputStream(),sock.getOutputStream());
            String hello=link.hello("{\"model\":\"Java 回环\",\"android\":\"test\",\"sdk\":22,\"frameCodec\":1}");
            if(!hello.contains("frameCodec"))throw new AssertionError("protocol");
            if(args.length>1&&args[1].equals("live")){
                FrameEncoder.Reference ref=null;
                for(int i=0;i<6;i++){
                    FrameEncoder.Packet packet=FrameEncoder.encode(CompressionTrial.source(0,i),2,i+1,ref,CompressionCheck::jpeg);
                    if(i==3){
                        Mixed.Feed feed=new Mixed.Feed();
                        Mixed.play(feed,packet.bytes,new byte[2560]);
                        Mixed.Times result=new Mixed(link,feed,null).run("voice","D","live",0,0,0,4096);
                        if(!result.response.equals("OK"))throw new AssertionError("voice failed");
                    }else link.transfer(packet.bytes,0,"请检查画面",text->{if(!text.equals("OK"))throw new AssertionError(text);});
                    ref=packet.reference;
                }
            }else{
                int n=CompressionTrial.run(link,CompressionCheck::jpeg,(pos,text)->{},()->false);
                if(n!=CompressionTrial.COUNT)throw new AssertionError("count");
            }
            link.ping();
        }
    }
}
