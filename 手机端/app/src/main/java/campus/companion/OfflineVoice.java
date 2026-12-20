package campus.companion;

import java.io.*;

/** 无系统中文音色时在手机内拼接普通话音节。音频始终留在本机。 */
final class OfflineVoice {
    private final byte[][] clips=new byte[65536][];
    private final short[] samples=new short[256];
    private static final String DIGITS="零一二三四五六七八九";
    private static final int MAX_BYTES=30*32000;
    OfflineVoice(InputStream stream)throws IOException{
        try(DataInputStream data=new DataInputStream(new BufferedInputStream(stream))){
            if(data.readInt()!=0x4e565031)throw new IOException("内置音库格式错误");
            int count=data.readUnsignedShort();
            for(int i=0;i<count;i++){
                int n=data.readUnsignedShort(),length=data.readUnsignedShort();
                if(n<1||length==0||length>32000)throw new IOException("音节长度异常");
                byte[] clip=new byte[length];
                for(int j=0;j<n;j++)clips[data.readChar()]=clip;
                data.readFully(clip);
            }
            if(data.read()!=-1)throw new IOException("音库存在多余数据");
        }
        for(int i=-127;i<=127;i++){
            double amp=(Math.pow(256,Math.abs(i)/127.0)-1)/255;
            samples[i&255]=(short)Math.round(Math.signum(i)*amp*25900);
        }
    }
    byte[] render(String source){
        String text=source.trim().replace("银行","银航").replace("行人","型人")
                .replace("一行","一航").replace("两行","两航").replace("重庆","虫庆")
                .replace("重量","众量").replace("重复","虫复").replace("长方形","常方形")
                .replace("长边","常边").replace("长度","常度");
        if(text.matches("[0-9零一二三四五六七八九][。.!！]?"))text="数字"+text.charAt(0);
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        int silence=0;
        for(int i=0;i<text.length();i++){
            char c=text.charAt(i);
            if(c>='０'&&c<='９')c=(char)(c-'０'+'0');
            if(c>='0'&&c<='9')c=DIGITS.charAt(c-'0');
            else if(c=='.'&&i>0&&i+1<text.length()&&Character.isDigit(text.charAt(i-1))
                    &&Character.isDigit(text.charAt(i+1)))c='点';
            else if(c>='a'&&c<='z')c=Character.toUpperCase(c);
            byte[] clip=clips[c];
            if(clip==null){
                if("，。？！、,.;:!?：；".indexOf(c)>=0)silence=2000;
                else if(Character.isWhitespace(c))silence=Math.max(silence,560);
                continue;
            }
            if(out.size()+2*(clip.length+silence)>MAX_BYTES)return new byte[0];
            for(int j=0;j<silence;j++){out.write(0);out.write(0);}
            for(byte b:clip){
                int value=samples[b&255];
                out.write(value);out.write(value>>8);
            }
            silence=72;
        }
        return out.toByteArray();
    }
}
