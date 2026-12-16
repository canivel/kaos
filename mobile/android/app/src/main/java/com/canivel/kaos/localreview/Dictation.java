package com.canivel.kaos.localreview;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import java.util.ArrayList;

/** One local capture, with no submission or connection to a review session. */
final class Dictation {
    static final int REQUEST = 321;
    private final Activity activity;
    private final Handler main = new Handler(Looper.getMainLooper());
    private SpeechRecognizer engine;
    private final Runnable timeout = () -> stop("Dictation timed out. Type or try again.");
    private TextView hint;
    private Button mic, finish;
    private String notice;

    Dictation(Activity activity) { this.activity = activity; }

    private boolean available() {
        if (Build.VERSION.SDK_INT < 31) return false;
        try { return SpeechRecognizer.isOnDeviceRecognitionAvailable(activity); }
        catch (RuntimeException unavailable) { return false; }
    }

    boolean recording() { return engine != null; }

    void clear() {
        stop(null);
        hint = null;
        mic = null;
        finish = null;
    }

    void permission(boolean granted) {
        notice = granted ? "Tap Dictate to start." : "Microphone access is off. Type your note.";
        if (hint != null) hint.setText(notice);
    }

    void bind(Button button, Button done, EditText input, TextView status) {
        finish = done;
        done.setVisibility(View.GONE);
        done.setOnClickListener(v -> {
            if (engine == null) return;
            done.setVisibility(View.GONE);
            try {
                status.setText("Transcribing on this device…");
                engine.stopListening();
            } catch (RuntimeException failure) { stop("No transcript received. Type or try again."); }
        });
        mic = button;
        hint = status;
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        if (!available()) {
            button.setVisibility(View.GONE);
            status.setText("Local speech is unavailable. Type your note.");
            return;
        }
        if (notice != null) status.setText(notice);
        button.setOnClickListener(v -> {
            if (recording()) { stop("Dictation cancelled."); return; }
            if (activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                activity.requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQUEST);
                return;
            }
            if (input == null || !input.isAttachedToWindow() || !available()) return;
            start(input);
        });
    }

    private void stop(String message) {
        main.removeCallbacks(timeout);
        SpeechRecognizer previous = engine;
        engine = null;
        if (previous != null) {
            try { previous.cancel(); } catch (RuntimeException ignored) {}
            try { previous.destroy(); } catch (RuntimeException ignored) {}
        }
        if (mic != null) mic.setText("Dictate");
        if (finish != null) finish.setVisibility(View.GONE);
        if (message != null && hint != null) hint.setText(message);
    }

    private void start(EditText input) {
        if (Build.VERSION.SDK_INT < 31) return;
        try {
            final SpeechRecognizer current = SpeechRecognizer.createOnDeviceSpeechRecognizer(activity);
            engine = current;
            current.setRecognitionListener(new RecognitionListener() {
                public void onReadyForSpeech(Bundle b) {}
                public void onBeginningOfSpeech() {}
                public void onRmsChanged(float rms) {}
                public void onBufferReceived(byte[] buffer) {}
                public void onEndOfSpeech() {
                    if (engine == current) hint.setText("Transcribing on this device…");
                }
                public void onError(int error) {
                    if (engine == current) stop("Could not transcribe locally. Type or try again.");
                }
                public void onPartialResults(Bundle b) {}
                public void onEvent(int type, Bundle b) {}
                public void onResults(Bundle b) {
                    if (engine != current) return;
                    ArrayList<String> results = b == null ? null :
                            b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    String text = results == null || results.isEmpty() ? "" : results.get(0);
                    String draft = NoteSpeech.append(input.getText().toString(), text);
                    if (draft == null || !input.isAttachedToWindow()) {
                        stop("No text added. Try a shorter note or type it.");
                        return;
                    }
                    stop("Review the transcript before sending.");
                    input.setText(draft);
                    input.setSelection(draft.length());
                }
            });
            Intent request = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            request.putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE,true);
            request.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            mic.setText("Cancel dictation");
            finish.setVisibility(View.VISIBLE);
            hint.setText("Listening on this device…");
            main.postDelayed(timeout,30000);
            current.startListening(request);
        } catch (RuntimeException unavailable) {
            stop("Local speech is unavailable. Type your note.");
        }
    }
}
