package com.kaosharness.companion.dev;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Typeface;
import android.graphics.BitmapFactory;
import android.util.Base64;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;
import org.json.*;

public final class Main extends Activity {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService queue = Executors.newSingleThreadExecutor();
    private final int accent = 0xffc4abff, bg = 0xff100e18;
    private String secret="", device="", status="Enter the invitation from your host.";
    private JSONObject snapshot;
    private boolean compare=true;
    private LinearLayout panel;
    private boolean busy, asking, visible;
    private int epoch;
    private final Runnable poll = new Runnable(){
        public void run(){
            if(!visible) return;
            if(!device.isEmpty() && !asking) request("status", secret);
            handler.postDelayed(this,5000);
        }
    };
    public void onCreate(Bundle bundle){
        super.onCreate(bundle);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        ScrollView scroll=new ScrollView(this);
        panel=new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(24),dp(54),dp(24),dp(54));
        scroll.setBackgroundColor(bg);
        scroll.addView(panel);
        setContentView(scroll);
        render();
    }
    protected void onResume(){super.onResume();visible=true;handler.post(poll);}
    protected void onPause(){visible=false;handler.removeCallbacks(poll);super.onPause();}
    protected void onDestroy(){epoch++;queue.shutdownNow();super.onDestroy();}
    private int dp(int n){return Math.round(getResources().getDisplayMetrics().density*n);}
    private TextView text(String s,int size,int color){
        TextView v=new TextView(this);
        v.setText(s);
        v.setTextSize(size);
        v.setTextColor(color);
        v.setPadding(0,dp(9),0,dp(9));
        panel.addView(v);
        return v;
    }
    private void button(String label,Runnable action){
        Button b=new Button(this);
        b.setAllCaps(false);
        b.setText(label);
        b.setTextColor(accent);
        b.setOnClickListener(v->action.run());
        panel.addView(b);
    }
    private void forget(){
        epoch++;
        busy=false;
        device=secret="";
        snapshot=null;
        status="Disconnected";
    }
    private void render(){
        panel.removeAllViews();
        text("Kaos    /    Software Factory",18,accent).setTypeface(Typeface.DEFAULT_BOLD);
        text(snapshot==null?"Pair a device":snapshot.optString("state","Waiting"),31,-1).setTypeface(Typeface.DEFAULT_BOLD);
        text(status,16,0xffcac7d5);
        if(device.isEmpty()){
            EditText invite=new EditText(this);
            invite.setHint("Single-use invitation");
            invite.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
            invite.setImportantForAutofill(EditText.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
            invite.setSaveEnabled(false);
            panel.addView(invite);
            button("Request access",()->request("pair",invite.getText().toString().trim()));
            return;
        }
        text("Device  "+device,14,accent).setTypeface(Typeface.MONOSPACE);
        if(snapshot!=null && snapshot.has("run")){
            JSONArray frames=snapshot.optJSONArray("frames");
            if(frames!=null&&frames.length()>0){
                button(compare?"View build details":"Compare browser evidence",()->{compare=!compare;render();});
            }
            if(compare&&frames!=null&&frames.length()>0){
                for(int i=0;i<frames.length()&&i<2;i++){
                    JSONObject frame=frames.optJSONObject(i);
                    String encoded=frame.optString("image");
                    if(encoded.length()>160000)continue;
                    try{
                        byte[] bytes=Base64.decode(encoded,Base64.DEFAULT);
                        BitmapFactory.Options dimensions=new BitmapFactory.Options();
                        dimensions.inJustDecodeBounds=true;
                        BitmapFactory.decodeByteArray(bytes,0,bytes.length,dimensions);
                        if(dimensions.outWidth<=0||dimensions.outHeight<=0||
                            dimensions.outWidth>960||dimensions.outHeight>600)continue;
                        String stage="before".equals(frame.optString("stage"))?"Before":"After";
                        text(stage,17,accent);
                        ImageView preview=new ImageView(this);
                        preview.setContentDescription(stage+" the change, final browser step");
                        preview.setAdjustViewBounds(true);
                        preview.setImageBitmap(BitmapFactory.decodeByteArray(bytes,0,bytes.length));
                        panel.addView(preview,new LinearLayout.LayoutParams(-1,-2));
                    }catch(IllegalArgumentException ignored){}
                }
                button("Refresh",()->request("status",secret));
                button("Disconnect",()->{forget();render();});
                return;
            }
            text(snapshot.optString("run"),13,0xffb2aebe);
            JSONArray rows=snapshot.optJSONArray("workers");
            for(int i=0;rows!=null&&i<rows.length();i++){
                JSONObject row=rows.optJSONObject(i);
                TextView v=text("Worker "+row.optInt("number")+"    ·    "+row.optString("state")+"\n"+
                    row.optInt("attempts")+" attempts    ·    "+row.optInt("violations")+" violations",16,-1);
                GradientDrawable card=new GradientDrawable();
                card.setColor(0xff24212e);
                card.setCornerRadius(dp(16));
                v.setBackground(card);
                v.setPadding(dp(16),dp(16),dp(16),dp(16));
                ((LinearLayout.LayoutParams)v.getLayoutParams()).bottomMargin=dp(8);
            }
            if(snapshot.optBoolean("verified"))text("✓   Verified",19,0xff86f6cf);
            for(String key:new String[]{"tests","browser"}){
                JSONArray results=snapshot.optJSONArray(key);
                for(int i=0;results!=null&&i<results.length();i++){
                    boolean ok=results.optJSONObject(i).optBoolean("passed");
                    text(key+" "+(i+1)+(ok?" passed":" failed"),15,ok?accent:0xffff9484);
                }
            }
            if(snapshot.has("patch")){
                TextView diff=text(snapshot.optString("patch"),13,-1);
                diff.setTypeface(Typeface.MONOSPACE);
                diff.setTextIsSelectable(true);
            }
            JSONArray notes=snapshot.optJSONArray("notes");
            if(notes!=null){
                text("Build discussion",20,accent);
                for(int i=0;i<notes.length();i++){
                    JSONObject note=notes.optJSONObject(i);
                    String author=note.optString("author");
                    text(device.equals(author)?"You":author,13,accent);
                    text(note.optString("text"),16,-1);
                }
                button("Add a note",()->{
                    if(busy||asking)return;
                    asking=true;
                    EditText input=new EditText(this);
                    input.setHint("Type or dictate a note");
                    input.setSingleLine(true);
                    input.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(480)});
                    new AlertDialog.Builder(this).setTitle("Message for reviewers and controllers")
                        .setView(input).setNegativeButton("Cancel",null)
                        .setPositiveButton("Send",(dialog,which)->{
                            String message=input.getText().toString().trim();
                            if(!message.isEmpty())request("note",secret,message);
                        }).setOnDismissListener(d->asking=false).show();
                });
            }
            JSONArray actions=snapshot.optJSONArray("actions");
            for(int i=0;actions!=null&&i<actions.length();i++){
                String action=actions.optString(i);
                String label="endorse".equals(action)?"Record review without applying":action+" build";
                button(label,()->{
                    if(busy || asking)return;
                    asking=true;
                    new AlertDialog.Builder(this).setMessage(label+"?").setNegativeButton("Back",null)
                        .setPositiveButton("Confirm",(dialog,which)->request(action,secret))
                        .setOnDismissListener(d->asking=false).show();
                });
            }
        }
        button("Refresh",()->request("status",secret));
        button("Disconnect",()->{forget();render();});
    }
    private void request(String action,String key){request(action,key,"");}
    private void request(String action,String key,String message){
        if(busy||!visible)return;
        if(!key.matches("[a-zA-Z0-9_-]{43}")){status="Enter the invitation from the host.";render();return;}
        busy=true;
        int generation=epoch;
        String ticket=snapshot==null?"":snapshot.optString("ticket");
        String id=device;
        queue.submit(()->{
            String fresh=ticket;
            HttpURLConnection conn=null;
            try {
                conn=(HttpURLConnection)new URL("http://127.0.0.1:48731/v1/build").openConnection(Proxy.NO_PROXY);
                conn.setConnectTimeout(4000);
                conn.setReadTimeout(5000);
                conn.setInstanceFollowRedirects(false);
                conn.setUseCaches(false);
                conn.setDoOutput(true);
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type","application/json");
                conn.setRequestProperty("Authorization","Bearer "+key);
                if(action.equals("note")){
                    HttpURLConnection renew=(HttpURLConnection)new URL("http://127.0.0.1:48731/v1/build").openConnection(Proxy.NO_PROXY);
                    try{
                        renew.setConnectTimeout(4000);
                        renew.setReadTimeout(5000);
                        renew.setInstanceFollowRedirects(false);
                        renew.setDoOutput(true);
                        renew.setRequestProperty("Content-Type","application/json");
                        renew.setRequestProperty("Authorization","Bearer "+key);
                        byte[] body=new JSONObject().put("device",id).toString().getBytes(StandardCharsets.UTF_8);
                        renew.setFixedLengthStreamingMode(body.length);
                        try(OutputStream out=renew.getOutputStream()){out.write(body);}
                        try(BufferedReader r=new BufferedReader(new InputStreamReader(renew.getInputStream(), StandardCharsets.UTF_8))){
                            fresh=new JSONObject(r.readLine()).getString("ticket");
                        }
                    }finally{renew.disconnect();}
                }
                byte[] bytes=new JSONObject().put("text",message).put("action",action).put("name","Android").put("ticket",fresh)
                    .put("device",id).toString().getBytes(StandardCharsets.UTF_8);
                conn.setFixedLengthStreamingMode(bytes.length);
                try(OutputStream out=conn.getOutputStream()){out.write(bytes);}
                if(conn.getResponseCode()!=200){
                    handler.post(()->{
                        if(generation!=epoch)return;
                        if("pair".equals(action)||"status".equals(action))forget();
                        snapshot=null;busy=false;
                        status="Access expired or build changed. Refresh or pair again.";
                        render();
                    });
                    return;
                }
                StringBuilder result=new StringBuilder();
                try(BufferedReader r=new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8))){
                    for(String s;(s=r.readLine())!=null;)result.append(s);
                }
                JSONObject response=new JSONObject(result.toString());
                handler.post(()->{
                    if(generation!=epoch)return;
                    busy=false;
                    if(response.has("secret")){
                        secret=response.optString("secret");
                        device=response.optString("device");
                        response.remove("secret");
                    }
                    snapshot=response;
                    status=response.has("accepted")?"Recorded · "+response.optString("accepted"):
                        response.has("run")?"Connected":"Confirm this ID on the host.";
                    render();
                });
            } catch(Exception error){
                handler.post(()->{
                    if(generation!=epoch)return;
                    busy=false;snapshot=null;
                    status="Host offline. Check the connection.";
                    render();
                });
            } finally {if(conn!=null)conn.disconnect();}
        });
    }
}
