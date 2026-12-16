package com.canivel.kaos.localreview;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.widget.*;
import java.io.File;
import java.nio.file.Files;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    private static final int WHITE=0xFFF7F6FB, DIM=0xFFB5B2C4, MINT=0xFF76F2CA, LILAC=0xFFBFA7FF;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService executor=Executors.newSingleThreadExecutor();
    private Session session;
    private final Dictation dictation=new Dictation(this);
    private boolean busy,active,confirming,uncertain;
    private int viewID;
    private AlertDialog confirmation;
    private String draft="",unconfirmed="";
    private LinearLayout screen;
    private ScrollView scroll;
    private EditText note;
    private JSONObject current;
    private boolean expanded, newTask;
    private String lastFrame="";
    private final Runnable tick=()->refresh();

    private int dp(int n) { return Math.round(n*getResources().getDisplayMetrics().density); }
    private LinearLayout stack() {
        LinearLayout group=new LinearLayout(this);
        group.setOrientation(LinearLayout.VERTICAL);
        return group;
    }
    private TextView text(LinearLayout box,String value,int size,int color) {
        TextView view=new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        if (size>=18) view.setTypeface(Typeface.DEFAULT_BOLD);
        if (size>=20) view.setAccessibilityHeading(true);
        view.setPadding(0,dp(9),0,dp(9));
        box.addView(view);
        return view;
    }
    private Button button(String label,Runnable click) {
        Button b=new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        boolean primary=label.equals("Request access") || label.equals("Review changes");
        boolean remove=label.equals("Cancel build") || label.equals("Disconnect");
        b.setTextColor(remove ? 0xFFFF979F : primary ? 0xFF171327 : LILAC);
        GradientDrawable surface=new GradientDrawable();
        surface.setCornerRadius(dp(14));
        surface.setColor(primary ? LILAC : remove ? 0xFF0E0D14 : 0xFF231F32);
        b.setBackground(new android.graphics.drawable.RippleDrawable(
            android.content.res.ColorStateList.valueOf(0x33FFFFFF),surface,null));
        b.setTextSize(16);
        b.setMinHeight(dp(48));
        LinearLayout.LayoutParams size=new LinearLayout.LayoutParams(-1,-2);
        size.topMargin=dp(8);
        b.setLayoutParams(size);
        b.setOnClickListener(v->{if (!busy) click.run();});
        screen.addView(b);
        return b;
    }
    private EditText entry(String hint,int input) {
        EditText field=new EditText(this);
        field.setInputType(input);
        field.setHint(hint);
        field.setMinHeight(dp(48));
        field.setSingleLine(true);
        field.setImeOptions(android.view.inputmethod.EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        field.setSaveEnabled(false);
        field.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        screen.addView(field);
        return field;
    }
    private void header() {
        dictation.clear();
        screen.removeAllViews();
        TextView brand=text(screen,session!=null && session.chat ? "aos    /    Remote" : "aos    /    Factory",19,WHITE);
        brand.setContentDescription(session!=null && session.chat ? "Kaos Remote" : "Kaos Factory");
        brand.setCompoundDrawablesRelativeWithIntrinsicBounds(R.drawable.kaos_mark,0,0,0);
        brand.setPadding(0,dp(8),0,dp(18));
    }
    private void home(String explanation) {
        main.removeCallbacks(tick);
        session=null;
        draft=unconfirmed="";
        newTask=false;
        uncertain=false;
        note=null;
        lastFrame="";
        current=null;
        expanded=false;
        header();
        text(screen,"Connect to Kaos",31,WHITE);
        text(screen,"Open Phone in Kaos chat or Pair a device in Factory. Enter the port and paste the full invitation.",16,DIM);
        EditText port=entry("Local port",InputType.TYPE_CLASS_NUMBER);
        port.setText("48731");
        EditText code=entry("Invitation code",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        button("Request access",()->{
            String token=code.getText().toString().trim();
            code.setText("");
            pair(token,port.getText().toString());
        });
        text(screen,explanation,15,DIM).setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
    }
    private void pair(String token,String port) {
        busy=true;
        executor.execute(()->{
            Session next=new Session();
            try {
                next.pair(token,Integer.parseInt(port));
                runOnUiThread(()->{
                    if (isDestroyed()) return;
                    session=next;
                    busy=false;
                    waiting(next.confirmation());
                    refresh();
                });
            } catch (Exception failure) {
                runOnUiThread(()->{ busy=false; home("Check the port and request a new invitation."); });
            }
        });
    }
    private void waiting(String status) {
        if (note!=null) draft=note.getText().toString();
        header();
        current=null;
        lastFrame="";
        note=null;
        text(screen,status,18,DIM).setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        button("Disconnect",()->send("leave",null,null));
    }
    private void refresh() {
        if (active && !busy && !confirming && session!=null) send("status",session.chat && current!=null ? current.optString("ticket",null) : null,null);
    }
    private void send(String action,String ticket,String message) {
        Session client=session;
        if (client==null || busy || !active) return;
        int started=viewID;
        main.removeCallbacks(tick);
        busy=true;
        executor.execute(()->{
            try {
                JSONObject result=client.send(action,ticket,message);
                runOnUiThread(()->{
                    if (isDestroyed() || client!=session) return;
                    busy=false;
                    if (action.equals("leave")) { home(""); return; }
                    if (!action.equals("status")) {
                        uncertain=false;
                        if (action.equals("send") || action.equals("new")) {
                            draft="";
                            newTask=false;
                            if (note!=null) note.setText("");
                        }
                        if (action.equals("note")) {
                            if (unconfirmed.equals(message)) unconfirmed="";
                            if (draft.trim().equals(message)) draft="";
                            if (note!=null && note.getText().toString().trim().equals(message)) note.setText("");
                        }
                        waiting("Request accepted. Refreshing the build…");
                        refresh();
                        return;
                    }
                    if (!active) return;
                    if (started!=viewID) { refresh();return; }
                    if (result.optString("state").equals("pending")) waiting(client.confirmation());
                    else if (!result.optString("state").equals("unchanged")) show(result);
                    if (active) main.postDelayed(tick,client.chat ?
                            (current!=null && current.optString("state").equals("working") ? 1000 : 2000) : 4000);
                });
            } catch (Exception failure) {
                runOnUiThread(()->{
                    if (isDestroyed() || client!=session) return;
                    busy=false;
                    if (action.equals("leave")) home("Disconnected locally. Revoke the device on the host.");
                    else if (failure instanceof SecurityException && action.equals("status"))
                        home("Access ended. Request a new invitation on the computer running Factory.");
                    else {
                        if (!action.equals("status")) uncertain=true;
                        if (action.equals("note")) unconfirmed=message;
                        waiting("Connection interrupted. Retrying status only.");
                        if (active) main.postDelayed(tick,4000);
                    }
                });
            }
        });
    }
    private void approve(String label,String action) { confirm(label,action,null); }
    private void confirm(String label,String action,String message) {
        if (current==null) return;
        String ticket=current.optString("ticket");
        confirming=true;
        main.removeCallbacks(tick);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(label+"?")
            .setMessage(message==null ? "This applies to the build you just reviewed." : "This note may already be in the discussion.")
            .setPositiveButton(message==null?"Confirm":"Send again",(d,which)->send(action,ticket,message))
            .setNegativeButton("Back",null).create();
        confirmation=dialog;
        dialog.setOnDismissListener(d->{confirmation=null;confirming=false;if(!busy)refresh();});
        dialog.show();
    }
    private void decision(String title,String description,String action,String value) {
        String ticket=current.optString("ticket");
        confirming=true;
        main.removeCallbacks(tick);
        confirmation=new AlertDialog.Builder(this).setTitle(title).setMessage(description)
                .setPositiveButton(title,(d,which)->send(action,ticket,value))
                .setNegativeButton("Back",null).create();
        confirmation.setOnDismissListener(d->{confirmation=null;confirming=false;if(!busy)refresh();});
        confirmation.show();
    }

    private void conversation(JSONObject data) {
        String revision=data.optString("ticket");
        if (lastFrame.equals(revision)) return;
        lastFrame=revision;
        if (note!=null) draft=note.getText().toString();
        note=null;
        header();
        String state=data.optString("state");
        text(screen,data.optString("project"),24,WHITE);
        text(screen,data.optString("agent")+" · "+data.optString("mode"),14,DIM);
        String label=state.equals("permission") ? "Permission needed" :
                state.equals("working") ? "Working" : state.equals("starting") ? "Starting task" : "Ready";
        text(screen,label,17,MINT).setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        JSONArray rows=data.optJSONArray("messages");
        for (int i=0;rows!=null && i<rows.length();i++) {
            JSONObject row=rows.optJSONObject(i);
            String role=row.optString("kind");
            if (role.equals("activity")) text(screen,row.optString("text"),14,LILAC);
            else {
                text(screen,role.equals("user") ? "YOU" : "AGENT",13,LILAC);
                text(screen,row.optString("text"),16,WHITE).setTextIsSelectable(true);
            }
        }
        if (uncertain) text(screen,"Check the conversation before repeating your last request.",15,WHITE);
        if (!data.optString("notice").isEmpty()) text(screen,data.optString("notice"),15,WHITE);
        JSONObject request=data.optJSONObject("permission");
        if (request!=null) {
            String detail=request.optString("title")+"\n"+request.optString("detail");
            text(screen,request.optString("title"),16,WHITE);
            if (request.optBoolean("canAllow")) button("Review request",()->
                    decision("Allow once",detail,"allow",request.optString("id")));
            button("Deny",()->decision("Deny",detail,"deny",request.optString("id")));
        } else if (state.equals("ready")) {
            note=entry(newTask ? "Describe the new task" : "Message the agent",InputType.TYPE_CLASS_TEXT);
            note.setText(draft);
            note.setSelection(draft.length());
            button(newTask ? "Start task" : "Send message",()->{
                String value=note.getText().toString().trim();
                if (value.isEmpty() || value.startsWith("/") || value.getBytes(StandardCharsets.UTF_8).length>3200) {
                    note.setError("Enter a plain message up to 3,200 bytes.");return;
                }
                send(newTask?"new":"send",revision,value);
            });
            JSONArray tasks=data.optJSONArray("tasks");
            if (tasks!=null && tasks.length()<20) button(newTask?"Cancel new task":"New task",()->{
                if (!newTask && note.length()>0) {note.setError("Clear this draft first.");return;}
                newTask=!newTask;lastFrame="";conversation(data);
            });
            for(int i=0;tasks!=null && i<tasks.length();i++) {
                JSONObject task=tasks.optJSONObject(i);
                if (!task.optString("id").equals(data.optString("conversation")))
                    button("Open · "+task.optString("title"),()->{
                        if(note.length()>0){note.setError("Clear this draft first.");return;}
                        newTask=false;send("switch",revision,task.optString("id"));
                    });
            }
        } else if (state.equals("working"))
            button("Stop task",()->decision("Stop task","Stop this turn on the computer?","stop",null));
        button("Disconnect",()->send("leave",null,null));
        scroll.post(()->scroll.fullScroll(View.FOCUS_DOWN));
    }

    private void show(JSONObject build) {
        current=build;
        if ("chat".equals(build.optString("role"))) {conversation(build);return;}
        String frame=build.optString("state")+build.optString("workers")+build.optString("notes")+
            build.optString("updated")+build.optString("actions")+build.optString("usage")+
            build.optString("role")+build.optString("verified")+build.optString("tests")+
            build.optString("patch")+build.optString("endorsed")+expanded;
        if (lastFrame.equals(frame)) return;
        lastFrame=frame;
        if (note!=null) draft=note.getText().toString();
        note=null;
        header();
        LinearLayout card=stack();
        GradientDrawable surface=new GradientDrawable();
        surface.setCornerRadius(dp(18));
        surface.setColor(0xFF221F30);
        card.setPadding(dp(18),dp(8),dp(18),dp(10));
        card.setBackground(surface);
        screen.addView(card);
        String state=build.optString("state");
        text(card,state.equals("review")?"Ready for review":state,28,WHITE)
            .setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        text(card,"Access · "+build.optString("role"),16,LILAC);
        JSONArray workers=build.optJSONArray("workers");
        int count=workers==null?0:workers.length(),done=0;
        for (int i=0;i<count;i++)
            if (workers.optJSONObject(i).optString("state").equals("finished")) done++;
        text(card,count==1 && done==1?"Assignment finished":done+" of "+count+" finished",16,WHITE);
        ProgressBar bar=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        bar.setMax(Math.max(1,count));
        bar.setProgress(done);
        bar.setContentDescription("Assignment progress");
        bar.setProgressTintList(android.content.res.ColorStateList.valueOf(MINT));
        card.addView(bar);
        JSONObject usage=build.optJSONObject("usage");
        if (usage!=null && usage.has("calls")) text(card,usage.optInt("calls")+" model calls",14,DIM);
        boolean ok=build.optBoolean("verified");
        text(screen,ok?"Verification passed":"Verification incomplete",19,ok?MINT:DIM);
        for (int i=0;i<count;i++) {
            JSONObject w=workers.optJSONObject(i);
            text(screen,"Assignment "+w.optInt("number")+"    ·    "+w.optString("state"),16,WHITE);
        }
        if (build.has("patch")) {
            button(expanded?"Hide changes":"Review changes",()->{expanded=!expanded;show(current);});
            if (expanded) text(screen,build.optString("patch"),13,WHITE).setTypeface(Typeface.MONOSPACE);
        }
        if (build.optBoolean("endorsed")) text(screen,"Endorsed. The owner can apply these changes.",16,MINT);
        if (uncertain) text(screen,"Delivery uncertain. Check the discussion and build before trying again.",16,WHITE);
        JSONArray actions=build.optJSONArray("actions");
        for (int i=0; actions!=null && i<actions.length(); i++) {
            String action=actions.optString(i);
            String label;
            switch(action) {
                case "endorse": label="Endorse changes"; break;
                case "pause": label="Pause build"; break;
                case "cancel": label="Cancel build"; break;
                default: continue;
            }
            button(label,()->approve(label,action));
        }
        JSONArray notes=build.optJSONArray("notes");
        if (notes!=null) {
            text(screen,"Discussion",20,WHITE);
            for (int i=0;i<notes.length();i++) text(screen,notes.optJSONObject(i).optString("text"),16,WHITE);
            note=entry("Add a note",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
            note.setText(draft);
            TextView hint=text(screen,"On-device speech adds text here. Review before sending.",14,DIM);
            dictation.bind(button("Dictate",()->{}),button("Finish dictation",()->{}),note,hint);
            button("Send note",()->{
                if (dictation.recording()) {
                    hint.setText("Finish or cancel dictation before sending.");
                    return;
                }
                String value=note.getText().toString().trim();
                if (!value.isEmpty() && value.codePointCount(0,value.length())<=480
                        && value.codePoints().noneMatch(Character::isISOControl)) {
                    if (value.equals(unconfirmed)) confirm("Resend note","note",value);
                    else send("note",current.optString("ticket"),value);
                } else note.setError("Enter one line up to 480 characters.");
            });
        }
        button("Refresh",this::refresh);
        button("Disconnect",()->send("leave",null,null));
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        if (!BuildConfig.DEBUG) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        scroll=new ScrollView(this);
        scroll.setBackgroundColor(0xFF0E0D14);
        screen=stack();
        screen.setPadding(dp(22),dp(46),dp(22),dp(54));
        scroll.addView(screen);
        setContentView(scroll);
        home("");
        if (BuildConfig.DEBUG && (android.os.Build.FINGERPRINT.contains("generic")
                || android.os.Build.PRODUCT.startsWith("sdk_"))) {
            File seed=new File(getFilesDir(),"local-pilot.json");
            if (seed.exists()) {
                try {
                    JSONObject qa=new JSONObject(new String(Files.readAllBytes(seed.toPath()),StandardCharsets.UTF_8));
                    if (seed.delete()) pair(qa.getString("code"),qa.getString("port"));
                } catch (Exception ignored) { home("Simulator fixture unavailable."); }
            }
        }
    }
    @Override protected void onResume() {
        super.onResume();
        active=true;
        refresh();
    }
    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request,permissions,results);
        if (request==Dictation.REQUEST) dictation.permission(results.length>0 &&
            results[0]==android.content.pm.PackageManager.PERMISSION_GRANTED);
    }
    @Override protected void onPause() {
        dictation.clear();
        active=false;
        viewID++;
        if (confirmation!=null) confirmation.dismiss();
        main.removeCallbacks(tick);
        if (session!=null) waiting("Checking access…");
        super.onPause();
    }
    @Override protected void onDestroy() { dictation.clear();main.removeCallbacks(tick);executor.shutdownNow();super.onDestroy(); }
}
