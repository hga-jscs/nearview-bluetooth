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
    static final int PHOTO=0,VOICE=1,LAB=2,SETTINGS=3;
    Spinner peers,policy,window,codec,edge,frames,interval,enhance,voiceMode,modelMode;
    final int[] phoneVideo=new int[3];
    int peerVideo=3,frameLimit=10;
    TextView codecNote,modelNote;
    Switch speak,compress,improve;
    LinearLayout dialogueCard;
    Switch attach,jarvis,readSegments;
    Button chatEntry,taskEntry,newThread;
    TextView taskHint,step,plan;
    boolean dialogue,taskMode,legacyVoice;
    Spinner normalVoice,butlerVoice,roleSpeed;
    Button checkRole;
    TextView roleNote,roleResult;
    static final String[] ROLES={"跟随电脑","派蒙","九条裟罗","奥兹","戴因斯雷布"};
    Button wait,bench,capture,ask,hold,transport,pairedRun,cancel,compression,windows,checkVoice,autoRun;
    Button power,startPower,backToLab,presets;
    TextView status,info,answer,voiceState,pill,labInfo,answerType,route,powerInfo,powerHint,availability;
    EditText question;
    ImageView sent;
    TextureView view;
    FocusView focus;
    FrameLayout stage;
    LinearLayout dock,scene,lab,preferences,promptBar,powerTitle,powerPanel;
    ScrollView page;
    ProgressBar progress;
    final Button[] tabs=new Button[4];
    int mode=PHOTO;
    boolean powerDetail;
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
    private void presets(View anchor){
        PopupMenu m=new PopupMenu(this,anchor);
        String[] items={"这是什么数字？只回答数字。","图中物体是什么颜色？","请读出中间的文字。","我面前有什么？用一句话回答。"};
        for(String item:items)m.getMenu().add(item);
        m.setOnMenuItemClickListener(i->{question.setText(i.getTitle());question.setSelection(0);return true;});
        m.show();
    }
    void makePage(){
        getWindow().setStatusBarColor(INK);getWindow().setNavigationBarColor(INK);
        LinearLayout root=group(null,1,0,0);root.setBackgroundColor(BG);
        root.setFocusableInTouchMode(true);
        LinearLayout top=group(root,0,0,0);top.setPadding(dp(16),dp(6),dp(14),dp(4));
        ImageView logo=new ImageView(this);
        logo.setImageResource(getApplicationInfo().icon);add(top,logo,35,35,0,0);
        label(top,"近景助手",20,INK,true,1,7);
        pill=label(top,"蓝牙未连接",13,MUTED,true,0,0);
        pill.setPadding(dp(12),dp(9),dp(12),dp(9));
        page=new ScrollView(this);page.setFillViewport(true);add(root,page,-1,0,1,0);
        LinearLayout body=group(null,1,0,0);body.setPadding(dp(14),0,dp(14),dp(16));
        page.addView(body);
        dock=group(body,1,0,5);dock.setBackground(surface(WHITE,15));
        dock.setPadding(dp(10),dp(5),dp(7),dp(7));
        LinearLayout link=group(dock,0,0,0);
        peers=new Spinner(this,Spinner.MODE_DIALOG);peers.setPrompt("选择配对电脑");
        peers.setContentDescription("蓝牙电脑");add(link,peers,0,46,1,0);
        wait=button(link,"等待电脑连接",false,44,0,3);wait.setPadding(dp(10),0,dp(10),0);
        status=label(dock,"",12,MUTED,false,0,1);status.setPadding(dp(5),0,dp(3),0);
        route=label(body,"",12,MUTED,false,0,5);
        powerTitle=group(body,0,0,6);
        label(powerTitle,"多帧与能耗对照",18,INK,true,1,0);
        backToLab=button(powerTitle,"返回实验",false,44,0,4);
        dialogueCard=group(body,1,12,8);
        dialogueCard.setBackground(surface(WHITE,15));
        LinearLayout entries=group(dialogueCard,0,0,0);
        chatEntry=button(entries,"语音交互",true,44,1,0);
        taskEntry=button(entries,"Codex 任务",false,44,1,6);
        LinearLayout switches=group(dialogueCard,0,0,4);
        attach=smallSwitch(switches,"附画面");
        jarvis=smallSwitch(switches,"贾维斯");
        readSegments=smallSwitch(switches,"朗读");
        newThread=button(dialogueCard,"新建会话",false,40,0,5);
        taskHint=label(dialogueCard,"",12,MUTED,false,0,4);
        makeCamera(body);
        makeQuestions(body);
        makeExperiments(body);
        makeSettings(body);
        cancel=button(root,"取消本次任务",false,48,0,0);paint(cancel,0xffffe6e5,0xffab342a,0);
        LinearLayout rail=group(root,0,6,0);rail.setBackgroundColor(WHITE);rail.setElevation(dp(5));
        String[] names={"拍照提问","语音交互","实验","设置"};
        for(int i=0;i<tabs.length;i++){
            Button tab=button(rail,names[i],false,56,1,0);
            tab.setTextSize(12);tab.setPadding(0,0,0,0);tab.setGravity(Gravity.CENTER);
            tab.setCompoundDrawablePadding(dp(3));
            tabs[i]=tab;
        }
        setContentView(root);
    }
    private Switch smallSwitch(LinearLayout row,String name){
        Switch sw=new Switch(this);sw.setShowText(false);sw.setText(name);sw.setTextSize(12);
        sw.setTextColor(INK);sw.setSwitchMinWidth(dp(32));sw.setSwitchPadding(dp(3));
        add(row,sw,0,44,1,0);return sw;
    }
    private void makeCamera(LinearLayout body){
        stage=new FrameLayout(this);
        GradientDrawable shade=new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xff213967,0xff0e1b34});
        shade.setCornerRadius(dp(18));stage.setBackground(shade);stage.setClipToOutline(true);
        int height=Math.max(160,Math.min(282,(int)(getResources().getDisplayMetrics().heightPixels/getResources().getDisplayMetrics().density*.303f)));
        add(body,stage,-1,height,0,8);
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
    }
    private void makeQuestions(LinearLayout body){
        promptBar=group(body,0,0,10);promptBar.setBackground(surface(WHITE,14));
        question=new EditText(this);question.setSingleLine(true);question.setTextSize(15);question.setTextColor(INK);
        question.setBackground(null);question.setHint("输入想问的问题");question.setPadding(dp(12),0,dp(3),0);
        question.setText("这是什么数字？只回答数字。");question.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_DONE);
        question.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(180)});
        add(promptBar,question,0,50,1,0);
        presets=button(promptBar,"常用",false,42,0,0);presets.setPadding(dp(12),0,dp(12),0);
        presets.setOnClickListener(this::presets);
        promptBar.setPadding(0,0,dp(4),0);
        scene=group(body,1,0,10);
        ask=button(scene,"拍照提问",true,52,0,0);
        hold=button(scene,"按住说话",true,54,0,0);
        LinearLayout card=group(scene,1,15,12);card.setBackground(surface(WHITE,17));
        plan=label(card,"",13,MUTED,false,0,3);plan.setVisibility(View.GONE);
        step=label(card,"",13,MUTED,false,0,3);step.setVisibility(View.GONE);
        answerType=label(card,"模型回答",13,BLUE,true,0,0);
        answer=label(card,"等待提问",20,INK,true,0,6);answer.setTextIsSelectable(true);
        info=label(card,"连接电脑后，打开相机并对准目标。",13,MUTED,false,0,6);
    }
    private void makeExperiments(LinearLayout body){
        powerPanel=group(body,1,0,10);
        startPower=button(powerPanel,"开始测量",true,50,0,0);
        powerInfo=label(powerPanel,"",15,INK,true,0,10);
        powerInfo.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        powerHint=label(powerPanel,"",13,MUTED,false,0,6);
        lab=group(body,1,0,0);
        LinearLayout live=group(lab,1,14,8);live.setBackground(surface(WHITE,16));
        power=button(live,"多帧与能耗对照",true,50,0,0);
        label(live,"使用相机和本地模型。拔线后可选约 2 分钟或 10 分钟的测量。",13,MUTED,false,0,8);
        LinearLayout replay=group(lab,1,14,12);replay.setBackground(surface(WHITE,16));
        label(replay,"传输与回放",18,INK,true,0,0);
        labInfo=label(replay,"连接电脑后选择实验。",13,MUTED,false,0,5);
        progress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        progress.setProgressTintList(ColorStateList.valueOf(BLUE));add(replay,progress,-1,9,0,5);
        autoRun=button(replay,"无人值守实验",true,48,0,8);
        bench=button(replay,"蓝牙测速   ·   20 轮",false,46,0,8);
        transport=button(replay,"四种调度对照   ·   80 轮",false,46,0,8);
        pairedRun=button(replay,"50 题配对回放   ·   100 轮",false,46,0,8);
        compression=button(replay,"三种压缩对照   ·   54 帧",false,46,0,8);
        windows=button(replay,"四档窗口对照   ·   20 轮",false,46,0,8);
        label(replay,"这五项使用内置素材，无需相机和麦克风。请保持前台，在电脑「数据审计」查看结果。",13,MUTED,false,0,10);
    }
    private LinearLayout section(String title){
        LinearLayout card=group(preferences,1,14,10);card.setBackground(surface(WHITE,16));
        label(card,title,14,BLUE,true,0,0);
        return card;
    }
    private LinearLayout option(LinearLayout card,String name,String help){
        LinearLayout row=group(card,0,0,9);
        row.setPadding(0,dp(4),0,dp(4));
        LinearLayout text=group(null,1,0,0);add(row,text,0,-2,1,0);
        label(text,name,16,INK,true,0,0);
        label(text,help,13,MUTED,false,0,3);
        return row;
    }
    private Switch toggle(LinearLayout card,String name,String help,boolean initial){
        LinearLayout row=option(card,name,help);
        Switch toggle=new Switch(this);toggle.setContentDescription(name);toggle.setShowText(false);
        toggle.setChecked(initial);toggle.setSwitchMinWidth(dp(44));
        int[][] states={{android.R.attr.state_checked},{}};
        // Android 5 还没有 Switch.setThumbTintList，直接给可绘制对象着色。
        Drawable thumb=toggle.getThumbDrawable(),track=toggle.getTrackDrawable();
        if(thumb!=null)thumb.mutate().setTintList(new ColorStateList(states,new int[]{BLUE,WHITE}));
        if(track!=null)track.mutate().setTintList(new ColorStateList(states,new int[]{0xffa5baff,0xffa5b2c6}));
        add(row,toggle,-2,48,0,12);
        row.setOnClickListener(v->{if(toggle.isEnabled())toggle.toggle();});
        return toggle;
    }
    private Spinner choice(LinearLayout card,String name,String help,String[] items,int initial){
        LinearLayout row=option(card,name,help);
        Spinner spinner=new Spinner(this,Spinner.MODE_DIALOG);
        spinner.setPrompt(name);spinner.setContentDescription(name);
        ArrayAdapter<String> choices=new ArrayAdapter<String>(this,android.R.layout.simple_spinner_item,items){
            @Override public boolean areAllItemsEnabled(){return false;}
            @Override public boolean isEnabled(int position){
                if(spinner==codec&&position>=2)return (supportedVideo()&(1<<(position-2)))!=0;
                if(spinner==frames)return FrameSeries.COUNTS[position]<=frameLimit;
                return true;
            }
            @Override public View getDropDownView(int position,View convert,ViewGroup parent){
                TextView text=(TextView)super.getDropDownView(position,convert,parent);
                boolean enabled=isEnabled(position);
                text.setEnabled(enabled);
                text.setText(items[position]+(enabled?"":spinner==codec?"  ·  不可用":"  ·  请更新电脑端"));
                return text;
            }
            @Override public View getView(int position,View convert,ViewGroup parent){
                TextView text=(TextView)super.getView(position,convert,parent);
                text.setTextSize(14);text.setTextColor(BLUE);text.setGravity(Gravity.END|Gravity.CENTER_VERTICAL);
                text.setPadding(0,0,dp(4),0);return text;
            }
        };
        choices.setDropDownViewResource(android.R.layout.select_dialog_singlechoice);
        spinner.setAdapter(choices);spinner.setSelection(initial);
        add(row,spinner,126,48,0,6);
        row.setOnClickListener(v->{if(spinner.isEnabled())spinner.performClick();});
        return spinner;
    }
    private void makeSettings(LinearLayout body){
        preferences=group(body,1,0,0);
        LinearLayout models=section("视觉问答");
        modelMode=choice(models,"回答方式","拍照与普通语音共用。Codex 任务由电脑单独开启。",new String[]{"本地模型","Codex","API"},0);
        modelNote=label(models,"画面留在手机和电脑之间，无需联网。",13,MUTED,false,0,6);
        LinearLayout roles=section("角色朗读");
        normalVoice=choice(roles,"问答与任务","语音、任务和新版拍照电脑朗读共用。",ROLES,0);
        butlerVoice=choice(roles,"贾维斯代配","只改变声音，不会执行任务。",ROLES,0);
        String[] speeds=new String[14];speeds[0]="跟随电脑";
        for(int i=1;i<speeds.length;i++)speeds[i]=String.format(java.util.Locale.US,"%.2f ×",(70+i*5)/100.0);
        roleSpeed=choice(roles,"角色语速","所有角色共用。",speeds,0);
        roleNote=label(roles,"",13,MUTED,false,0,6);
        checkRole=button(roles,"角色静音检测",false,44,0,8);
        roleResult=label(roles,"",13,MUTED,false,0,6);roleResult.setVisibility(View.GONE);
        roleResult.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        LinearLayout playback=section("回答与声音");
        speak=toggle(playback,"拍照与旧版朗读","新版语音请在「语音交互」页开启角色朗读。",false);
        voiceMode=choice(playback,"朗读方式","手机离线优先速度，电脑合成更自然。",
                new String[]{"手机离线","电脑拟人"},0);
        voiceState=label(playback,"正在检测离线中文音色",13,MUTED,false,0,6);
        checkVoice=button(playback,"静音检测",false,44,0,8);
        checkVoice.setVisibility(View.GONE);
        LinearLayout series=section("连续取景");
        label(series,"语音附图只沿用画面长边。说话时自动选 1 至 3 帧，以独立 JPEG 发送。",13,MUTED,false,0,5);
        availability=label(series,"",13,MUTED,false,0,5);
        edge=choice(series,"画面长边","像素越高，细节越多，传输量越大。",
                new String[]{"320 px","640 px","960 px"},1);
        String[] frameNames=new String[FrameSeries.COUNTS.length];
        for(int i=0;i<frameNames.length;i++)frameNames[i]=FrameSeries.COUNTS[i]+" 帧";
        frames=choice(series,"关键帧数","用于拍照提问和旧版语音。",frameNames,1);
        interval=choice(series,"取帧间隔","间隔越长，覆盖的时间越长。",new String[]{"250 ms","500 ms","1000 ms"},1);
        LinearLayout visual=section("画面处理");
        compress=toggle(visual,"多帧压缩","减少重复画面的传输。关闭后逐帧发送整图 JPEG。",true);
        codec=choice(visual,"压缩方式","自适应按画面变化选编码。视频编码按组传输。",
                new String[]{FrameEncoder.METHODS[FrameEncoder.BACKGROUND],FrameEncoder.METHODS[FrameEncoder.ADAPTIVE],"H.264","H.265"},1);
        codecNote=label(visual,"",13,MUTED,false,0,3);
        improve=toggle(visual,"画面增强","在电脑上处理图像。关闭后使用原图。",false);
        enhance=choice(visual,"增强方式","改善文字边缘或明暗差异。",new String[]{"轻锐化","增强对比"},0);
        LinearLayout voice=section("语音传输");
        policy=choice(voice,"调度策略","决定语音和画面的发送顺序。",
                new String[]{"A  顺序","B  先入先出","C  语音优先","D  限窗"},3);
        window=choice(voice,"发送窗口","限制策略 D 下未确认的图像数据量。",
                new String[]{"2 KiB","4 KiB","8 KiB","16 KiB"},1);
        compress.setOnCheckedChangeListener((v,on)->syncOptions());
        improve.setOnCheckedChangeListener((v,on)->syncOptions());
        policy.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> v){}
            public void onItemSelected(AdapterView<?> v,View row,int index,long id){syncOptions();}
        });
        syncOptions();
    }
    void syncOptions(){
        ((View)codec.getParent()).setVisibility(compress.isChecked()?View.VISIBLE:View.GONE);
        ((View)enhance.getParent()).setVisibility(improve.isChecked()?View.VISIBLE:View.GONE);
        ((View)window.getParent()).setVisibility(policy.getSelectedItemPosition()==3?View.VISIBLE:View.GONE);
        int mask=supportedVideo();
        codecNote.setVisibility(compress.isChecked()?View.VISIBLE:View.GONE);
        String local=mask==3?"支持 H.264 和 H.265":mask==1?"支持 H.264，H.265 不可用":
                mask==2?"支持 H.265，H.264 不可用":"H.264 和 H.265 均不可用";
        codecNote.setText((peerVideo==0?"电脑端未启用视频解码":edge.getSelectedItem()+" · "+local)
                +(videoUnavailable()?"。请更换压缩方式。":""));
        codecNote.setTextColor(videoUnavailable()?0xffb33a2a:MUTED);
    }
    int supportedVideo(){return phoneVideo[Math.max(0,edge.getSelectedItemPosition())]&peerVideo;}
    boolean videoUnavailable(){
        int method=selectedMethod();
        return method>=FrameSeries.AVC&&(supportedVideo()&(1<<(method-FrameSeries.AVC)))==0;
    }
    int frameCount(){return FrameSeries.COUNTS[Math.max(0,frames.getSelectedItemPosition())];}
    int selectedMethod(){
        return compress.isChecked()?FrameEncoder.BACKGROUND+codec.getSelectedItemPosition():FrameEncoder.JPEG;
    }
    int selectedAdjustment(){
        return improve.isChecked()?1+enhance.getSelectedItemPosition():0;
    }
    boolean showingCamera(){return mode==PHOTO||(mode==VOICE&&(legacyVoice||attach.isChecked()))||powerDetail;}
    void layoutMode(){
        for(int i=0;i<tabs.length;i++){
            boolean selected=i==mode;
            int color=selected?BLUE:MUTED;
            paint(tabs[i],selected?SOFT:Color.TRANSPARENT,color,13);
            tabs[i].setSelected(selected);
            tabs[i].setCompoundDrawables(null,new NavigationIcon(i,color),null,null);
        }
        dialogueCard.setVisibility(mode==VOICE&&!legacyVoice?View.VISIBLE:View.GONE);
        jarvis.setVisibility(taskMode?View.GONE:View.VISIBLE);
        newThread.setVisibility(taskMode?View.VISIBLE:View.GONE);
        paint(chatEntry,!taskMode?BLUE:SOFT,!taskMode?WHITE:BLUE,11);
        paint(taskEntry,taskMode?BLUE:SOFT,taskMode?WHITE:BLUE,11);
        chatEntry.setSelected(!taskMode);taskEntry.setSelected(taskMode);
        stage.setVisibility(showingCamera()?View.VISIBLE:View.GONE);
        scene.setVisibility(mode==PHOTO||mode==VOICE?View.VISIBLE:View.GONE);
        promptBar.setVisibility(mode==PHOTO||powerDetail?View.VISIBLE:View.GONE);
        ask.setVisibility(mode==PHOTO?View.VISIBLE:View.GONE);
        hold.setVisibility(mode==VOICE?View.VISIBLE:View.GONE);
        lab.setVisibility(mode==LAB&&!powerDetail?View.VISIBLE:View.GONE);
        powerTitle.setVisibility(powerDetail?View.VISIBLE:View.GONE);
        powerPanel.setVisibility(powerDetail?View.VISIBLE:View.GONE);
        preferences.setVisibility(mode==SETTINGS?View.VISIBLE:View.GONE);
    }

    private final class NavigationIcon extends Drawable {
        private final Paint pen=new Paint(Paint.ANTI_ALIAS_FLAG);
        private final int item;
        NavigationIcon(int index,int color){
            item=index;setBounds(0,0,dp(23),dp(23));
            pen.setStyle(Paint.Style.STROKE);pen.setColor(color);pen.setStrokeWidth(1.8f);
            pen.setStrokeCap(Paint.Cap.ROUND);pen.setStrokeJoin(Paint.Join.ROUND);
        }
        @Override public void draw(Canvas canvas){
            canvas.save();canvas.translate(getBounds().left,getBounds().top);
            canvas.scale(getBounds().width()/24f,getBounds().height()/24f);
            if(item==PHOTO){
                canvas.drawRoundRect(2,6,22,21,3,3,pen);
                canvas.drawLine(9,3,15,3,pen);canvas.drawCircle(12,13.5f,4,pen);
            }else if(item==VOICE){
                canvas.drawRoundRect(9,2,15,14,3,3,pen);
                canvas.drawArc(5,4,19,18,0,180,false,pen);
                canvas.drawLine(12,18,12,22,pen);canvas.drawLine(9,22,15,22,pen);
            }else if(item==LAB){
                Path flask=new Path();flask.moveTo(9,3);flask.lineTo(9,10);flask.lineTo(3,20);
                flask.quadTo(3,21,5,21);flask.lineTo(19,21);flask.quadTo(21,21,21,20);
                flask.lineTo(15,10);flask.lineTo(15,3);
                canvas.drawPath(flask,pen);canvas.drawLine(7,3,17,3,pen);canvas.drawLine(7,15,17,15,pen);
            }else{
                for(int y=5;y<=19;y+=7){
                    int x=y==12?16:8;
                    canvas.drawLine(3,y,x-2.5f,y,pen);canvas.drawLine(x+2.5f,y,21,y,pen);
                    canvas.drawCircle(x,y,2.5f,pen);
                }
            }
            canvas.restore();
        }
        @Override public void setAlpha(int alpha){pen.setAlpha(alpha);}
        @Override public void setColorFilter(ColorFilter filter){pen.setColorFilter(filter);}
        @Override public int getOpacity(){return PixelFormat.TRANSLUCENT;}
    }
}
