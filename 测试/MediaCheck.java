package campus.companion;
import java.io.*;
import java.util.*;
import java.nio.ByteBuffer;

public final class MediaCheck {
    static void check(boolean ok){if(!ok)throw new AssertionError();}
    public static void main(String[] args)throws Exception{
        OfflineVoice bank=new OfflineVoice(new FileInputStream(args[0]));
        byte[] seven=bank.render("7"),sample=bank.render("画面中央有一个红色的杯子。");
        check(seven.length>6000&&sample.length>seven.length);
        check(Arrays.equals(seven,bank.render("数字七")));
        check(!Arrays.equals(seven,bank.render("8")));
        check(bank.render("…").length==0);
        if(args.length>1)try(FileOutputStream out=new FileOutputStream(args[1])){out.write(sample);}
        int[] rgb={0xffff0000,0xffff0000,0xff0000ff,0xff0000ff,0xffff0000,0xffff0000,0xff0000ff,0xff0000ff};
        byte[] planar=new byte[12],semi=new byte[12];
        VideoPixels.convert(rgb,4,2,planar,false);VideoPixels.convert(rgb,4,2,semi,true);
        check((planar[0]&255)==82&&(planar[2]&255)==41);
        check((planar[8]&255)==90&&(planar[9]&255)==240&&(planar[10]&255)==240&&(planar[11]&255)==110);
        check(semi[8]==planar[8]&&semi[9]==planar[10]&&semi[10]==planar[9]&&semi[11]==planar[11]);
        byte[] sampleUnit={0,0,0,2,103,2,0,0,0,2,104,3};
        byte[] annex={0,0,0,1,103,2,0,0,0,1,104,3};
        check(Arrays.equals(annex,VideoPixels.annexB(ByteBuffer.wrap(sampleUnit))));
        check(Arrays.equals(annex,VideoPixels.annexB(ByteBuffer.wrap(annex))));
        try{VideoPixels.annexB(ByteBuffer.wrap(new byte[]{0,0,0,8,11}));throw new AssertionError();}
        catch(IOException expected){}
    }
}
