package com.canivel.kaos.localreview;

final class NoteSpeech {
    static String append(String original, String transcript) {
        if (transcript == null) return null;
        String spoken = transcript.replaceAll("[\\p{Z}\\s]+", " ").replaceAll("^ +| +$", "");
        if (spoken.isEmpty()) return null;
        String next = original + (original.isEmpty() || original.endsWith(" ") ? "" : " ") + spoken;
        if (next.codePointCount(0, next.length()) > 480
                || next.codePoints().anyMatch(c -> Character.isISOControl(c) || Character.getType(c) == Character.FORMAT))
            return null;
        return next;
    }
}
