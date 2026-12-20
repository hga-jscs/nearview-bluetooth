package campus.companion;

import android.app.Activity;
import android.graphics.*;
import android.graphics.drawable.*;
import android.content.res.ColorStateList;
import android.view.*;
import android.widget.*;

@SuppressWarnings("deprecation")
abstract class MobileLayout extends Activity {
    static final int INK=0xff142442,MUTED=0xff536783,BLUE=0xff304fe0,SOFT=0xffe9eeff,
            MINT=0xff00755f,WHITE=Color.WHITE,BG=0xfff2f5fb;
    Spinner peers,policy,window,codec,edge,frames,interval,enhance;
    LinearLayout seriesBox;
    Button power;
    TextView powerInfo;
    Button compression,windows,checkVoice;
    Button wait,bench,capture,ask,hold,transport,pairedRun,cancel,settings;
    TextView status,info,answer,voiceState,pill,labInfo,answerType,route;
    CheckBox speak;
    EditText question;
    ImageView sent;
    TextureView view;
    FocusView focus;
    LinearLayout scene,lab,voiceConfig,promptBar;
    ScrollView page;
    ProgressBar progress;
    final Button[] tabs=new Button[3];
    int mode=0;
    int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    GradientDrawable surface(int color,int radius){
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));return d;
    }
    private LinearLayout group(LinearLayout parent,int direction,int inset,int gap){
        LinearLayout p=new LinearLayout(this);p.setOrientation(direction);
        p.setPadding(dp(inset),dp(inset),dp(inset),dp(inset));
        if(direction==0)p.setGravity(Gravity.CENTER_VERTICAL);
        if(parent!=null)add(parent,p,-1,-2,0,gap);
        return p;
    }
    void add(LinearLayout p,View v,int w,int h,float weight,int gap){
        LinearLayout.LayoutParams q=new LinearLayout.LayoutParams(w<0?w:dp(w),h<0?h:dp(h),weight);
        if(p.getOrientation()==0)q.leftMargin=dp(gap);else q.topMargin=dp(gap);
        p.addView(v,q);
    }
    TextView label(LinearLayout p,String text,int size,int color,boolean bold,float weight,int gap){
        TextView v=new TextView(this);v.setText(text);v.setTextSize(size);v.setTextColor(color);
        v.setTypeface(Typeface.create("sans-serif-medium",bold?Typeface.BOLD:Typeface.NORMAL));
        add(p,v,weight>0?0:-2,-2,weight,gap);return v;
    }
    void paint(Button b,int bg,int fg,int radius){
        b.setTextColor(fg);
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x282858b8),surface(bg,radius),null));
    }
    Button button(LinearLayout p,String text,boolean primary,int height,float weight,int gap){
        Button b=new Button(this);b.setAllCaps(false);b.setTextSize(primary?16:14);b.setText(text);
        b.setStateListAnimator(null);b.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        b.setPadding(dp(6),0,dp(6),0);b.setMinWidth(0);b.setMinimumWidth(0);
        b.setMinHeight(0);b.setMinimumHeight(0);
        paint(b,primary?BLUE:SOFT,primary?WHITE:BLUE,12);
        add(p,b,weight>0?0:(p.getOrientation()==0?-2:-1),height,weight,gap);return b;
    }
    Spinner choices(LinearLayout p,String[] items,int gap,int idx){
        Spinner s=new Spinner(this);
        ArrayAdapter<String> a=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,items);
        a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        s.setAdapter(a);s.setSelection(idx);add(p,s,0,44,1,gap);return s;
    }
    private void presets(View anchor){
        PopupMenu m=new PopupMenu(this,anchor);
        String[] items={"这是什么数字？只回答数字。","图中物体是什么颜色？","请读出中间的文字。","我面前有什么？用一句话回答。"};
        for(String item:items)m.getMenu().add(item);
        m.setOnMenuItemClickListener(i->{question.setText(i.getTitle());question.setSelection(0);return true;});
        m.show();
    }
    void makePage(){
        getWindow().setStatusBarColor(INK);getWindow().setNavigationBarColor(INK);
        page=new ScrollView(this);page.setBackgroundColor(BG);page.setFillViewport(true);
        LinearLayout body=group(null,1,0,0);body.setPadding(dp(14),dp(12),dp(14),dp(24));
        page.addView(body);page.setVerticalScrollBarEnabled(false);
        LinearLayout top=group(body,0,0,0);
        ImageView logo=new ImageView(this);
        logo.setImageResource(getApplicationInfo().icon);add(top,logo,37,37,0,0);
        label(top,"近景助手",21,INK,true,1,7);
        pill=label(top,"蓝牙未连接",12,MUTED,true,0,0);pill.setPadding(dp(11),dp(6),dp(11),dp(6));
        LinearLayout dock=group(body,1,0,10);dock.setBackground(surface(WHITE,15));
        dock.setPadding(dp(10),dp(5),dp(7),dp(7));
        LinearLayout link=group(dock,0,0,0);peers=new Spinner(this);
        add(link,peers,0,43,1,0);
        wait=button(link,"等待电脑连接",false,42,0,3);wait.setPadding(dp(10),0,dp(10),0);
        status=label(dock,"",12,MUTED,false,0,1);status.setPadding(dp(5),0,dp(3),0);
        LinearLayout rail=group(body,0,4,10);rail.setBackground(surface(0xffe1e7f3,15));
        String[] names={"拍照提问","语音提问","实验"};
        for(int i=0;i<3;i++)tabs[i]=button(rail,names[i],false,38,1,0);
        scene=group(body,1,0,10);
        FrameLayout stage=new FrameLayout(this);
        GradientDrawable shade=new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xff213967,0xff0e1b34});
        shade.setCornerRadius(dp(18));stage.setBackground(shade);stage.setClipToOutline(true);
        int height=Math.max(160,Math.min(282,(int)(getResources().getDisplayMetrics().heightPixels/getResources().getDisplayMetrics().density*.303f)));
        add(scene,stage,-1,height,0,0);
        view=new TextureView(this);view.setVisibility(View.GONE);
        stage.addView(view,new FrameLayout.LayoutParams(dp(height*3/4),dp(height),Gravity.CENTER));
        focus=new FocusView(this);stage.addView(focus,new FrameLayout.LayoutParams(-1,-1));
        sent=new ImageView(this);sent.setScaleType(ImageView.ScaleType.FIT_CENTER);
        sent.setVisibility(View.GONE);sent.setContentDescription("本次发送的画面");
        FrameLayout.LayoutParams fp=new FrameLayout.LayoutParams(dp(45),dp(60),Gravity.BOTTOM|Gravity.LEFT);
        fp.leftMargin=dp(8);fp.bottomMargin=dp(9);stage.addView(sent,fp);
        capture=new Button(this);capture.setAllCaps(false);capture.setStateListAnimator(null);
        capture.setMinimumWidth(0);capture.setMinWidth(0);capture.setTextSize(13);capture.setPadding(dp(8),0,dp(8),0);
        paint(capture,0xfff1f5ff,INK,11);
        fp=new FrameLayout.LayoutParams(-2,dp(42),Gravity.RIGHT|Gravity.BOTTOM);
        fp.rightMargin=dp(8);fp.bottomMargin=dp(8);stage.addView(capture,fp);
        promptBar=group(scene,0,0,9);promptBar.setBackground(surface(WHITE,13));
        question=new EditText(this);question.setSingleLine(true);question.setTextSize(15);question.setTextColor(INK);
        question.setBackground(null);question.setHint("输入想问的问题");question.setPadding(dp(11),0,dp(3),0);
        question.setText("这是什么数字？只回答数字。");question.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_DONE);
        question.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(180)});
        add(promptBar,question,0,47,1,0);
        button(promptBar,"常用",false,39,0,0).setOnClickListener(this::presets);
        promptBar.setPadding(0,0,dp(4),0);
        ask=button(scene,"拍照提问",true,51,0,8);
        power=button(scene,"多帧与能耗对照",false,43,0,6);
        powerInfo=label(scene,"打开相机、拔掉充电线后测量。长边与帧数可在下方调整。",12,MUTED,false,0,5);
        hold=button(scene,"按住说话",true,54,0,8);
        LinearLayout card=group(scene,1,13,10);card.setBackground(surface(WHITE,16));
        answerType=label(card,"模型回答",12,BLUE,true,0,0);
        answer=label(card,"等待提问",20,INK,true,0,5);answer.setTextIsSelectable(true);
        info=label(card,"连接电脑后，打开相机并对准目标。",12,MUTED,false,0,4);
        speak=new CheckBox(this);speak.setText("朗读回答");speak.setTextColor(INK);speak.setEnabled(false);
        LinearLayout playback=group(card,0,0,2);
        add(playback,speak,0,40,1,0);
        checkVoice=button(playback,"静音检测",false,38,0,0);
        checkVoice.setVisibility(View.GONE);
        voiceState=label(card,"正在检测离线中文音色",12,MUTED,false,0,0);
        LinearLayout visual=group(scene,0,4,6);
        label(visual,"画面传输",13,MUTED,true,0,0);
        codec=choices(visual,FrameEncoder.METHODS,6,0);
        codec.setContentDescription("画面压缩方式");
        seriesBox=group(scene,1,11,3);seriesBox.setBackground(surface(WHITE,16));
        label(seriesBox,"连续取景    ·    长边与帧数",13,INK,true,0,0);
        LinearLayout size=group(seriesBox,0,0,0);
        edge=choices(size,new String[]{"320 px","640 px","960 px"},0,1);
        frames=choices(size,new String[]{"2 帧","3 帧","4 帧"},0,1);
        label(seriesBox,"取帧间隔    ·    电脑端处理",13,INK,true,0,5);
        LinearLayout tune=group(seriesBox,0,0,0);
        interval=choices(tune,new String[]{"250 ms","500 ms","1000 ms"},0,1);
        enhance=choices(tune,new String[]{"原图","轻锐化","增强对比"},0,0);
        seriesBox.setVisibility(View.GONE);
        settings=button(scene,"语音传输设置   ﹀",false,43,0,8);
        voiceConfig=group(scene,0,3,5);voiceConfig.setVisibility(View.GONE);
        policy=choices(voiceConfig,new String[]{"A  顺序","B  先入先出","C  语音优先","D  限窗"},0,3);
        window=choices(voiceConfig,new String[]{"2 KiB","4 KiB","8 KiB","16 KiB"},0,1);
        settings.setOnClickListener(v->{
            boolean expand=voiceConfig.getVisibility()!=View.VISIBLE;
            voiceConfig.setVisibility(expand?View.VISIBLE:View.GONE);
            settings.setText(expand?"收起设置  ·  窗口仅对 D 有效":"语音传输设置   ﹀");
            if(expand)page.post(()->page.fullScroll(View.FOCUS_DOWN));
        });
        lab=group(body,1,15,10);lab.setBackground(surface(WHITE,17));
        label(lab,"传输实验",18,INK,true,0,0);
        label(lab,"使用内置测试素材，无需开启相机和麦克风。保持手机在前台，结果自动保存到电脑。",13,MUTED,false,0,6);
        bench=button(lab,"蓝牙测速   ·   20 轮",false,47,0,14);
        transport=button(lab,"四种调度对照   ·   80 轮",true,52,0,8);
        pairedRun=button(lab,"50 题配对回放   ·   100 轮",false,47,0,8);
        compression=button(lab,"三种压缩对照   ·   54 帧",false,47,0,8);
        windows=button(lab,"四档窗口对照   ·   20 轮",false,47,0,8);
        label(lab,"压缩与窗口实验需电脑端 0.5 以上，不调用模型。",12,MUTED,false,0,8);
        labInfo=label(lab,"先连接电脑，回放前请预热模型。",14,INK,true,0,18);
        progress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        progress.setProgressTintList(ColorStateList.valueOf(BLUE));add(lab,progress,-1,10,0,9);
        cancel=button(body,"取消本次任务",false,46,0,8);paint(cancel,0xffffe6e5,0xffab342a,13);
        route=label(body,"手机通过蓝牙连接电脑  ·  离开前台将断开",12,MUTED,false,0,12);
        route.setGravity(Gravity.CENTER);
        setContentView(page);
    }
    void layoutMode(){
        for(int i=0;i<3;i++){
            paint(tabs[i],i==mode?WHITE:0x00000000,i==mode?BLUE:MUTED,11);
            tabs[i].setSelected(i==mode);
        }
        scene.setVisibility(mode==2?View.GONE:View.VISIBLE);lab.setVisibility(mode==2?View.VISIBLE:View.GONE);
        promptBar.setVisibility(mode==0?View.VISIBLE:View.GONE);
        ask.setVisibility(mode==0?View.VISIBLE:View.GONE);hold.setVisibility(mode==1?View.VISIBLE:View.GONE);
        settings.setVisibility(mode==1?View.VISIBLE:View.GONE);voiceConfig.setVisibility(View.GONE);
        settings.setText("语音传输设置   ﹀");
    }
}
