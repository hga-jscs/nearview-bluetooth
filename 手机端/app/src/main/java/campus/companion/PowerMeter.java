package campus.companion;

import android.content.*;
import android.os.BatteryManager;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.*;

/** 仅在用户主动发起对照时读取电池端遥测。全程保持取景、亮屏和蓝牙连接。 */
final class PowerMeter {
    private final Context context;
    private final BatteryManager manager;
    private final ArrayList<long[]> samples=new ArrayList<>();
    private long start;
    private Timer timer;
    PowerMeter(Context c){
        context=c.getApplicationContext();
        manager=(BatteryManager)context.getSystemService(Context.BATTERY_SERVICE);
    }
    private long value(int property){
        try{
            long v=manager.getLongProperty(property);
            return (v==Long.MIN_VALUE||v==Integer.MIN_VALUE)?-1:v;
        }catch(RuntimeException ignored){return -1;}
    }
    static boolean onBattery(Context context){
        Intent i=context.registerReceiver(null,new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        return i!=null&&i.getIntExtra(BatteryManager.EXTRA_PLUGGED,-1)==0;
    }
    private static long readCurrent(String name){
        try(BufferedReader r=new BufferedReader(new FileReader("/sys/class/power_supply/"+name+"/current_now"))){
            return Long.parseLong(r.readLine().trim());
        }catch(Exception ignored){return -1;}
    }
    private synchronized void sample(){
        if(timer==null)return;
        int mv=-1,plug=-1,state=-1;
        try{
            Intent i=context.registerReceiver(null,new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if(i!=null){
                mv=i.getIntExtra(BatteryManager.EXTRA_VOLTAGE,-1);
                plug=i.getIntExtra(BatteryManager.EXTRA_PLUGGED,-1);
                state=i.getIntExtra(BatteryManager.EXTRA_STATUS,-1);
            }
        }catch(RuntimeException ignored){}
        long current=value(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW);
        long from=0;
        long battery=readCurrent("battery"),bms=readCurrent("bms");
        if(current==-1||current==0){current=battery;from=1;}
        samples.add(new long[]{Mixed.now()-start,current,mv,plug,state,
          value(BatteryManager.BATTERY_PROPERTY_CHARGE_COUNTER),
          value(BatteryManager.BATTERY_PROPERTY_ENERGY_COUNTER),from,battery,bms});
    }
    synchronized void begin(){
        samples.clear();start=Mixed.now();timer=new Timer("PowerMeter",true);
        sample();
        timer.schedule(new TimerTask(){public void run(){sample();}},500,500);
    }
    synchronized void stop(){
        if(timer!=null){timer.cancel();timer=null;}
    }
    void finish(Link link,long experiment,int pair,boolean load,int first,int count)throws Exception{
        sample();stop();
        for(int k=0;k<samples.size();k+=24){
            JSONArray part=new JSONArray();
            for(int i=k;i<Math.min(samples.size(),k+24);i++)part.put(new JSONArray(samples.get(i)));
            JSONObject o=new JSONObject().put("run",experiment).put("pair",pair).put("load",load)
              .put("first",first).put("count",count).put("start",start).put("offset",k)
              .put("total",samples.size()).put("data",part);
            link.meter(o.toString().getBytes(StandardCharsets.UTF_8));
        }
    }
}
