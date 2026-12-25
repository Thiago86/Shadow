package com.sekironative.port;

import java.util.ArrayList;
import java.util.List;

/** Halving search for the one shader whose draws make a visual defect disappear when left out. */
final class HuntSteps {
    private List<String> suspects;
    private int size;
    private final List<List<String>> history = new ArrayList<>();
    private final List<Integer> sizes = new ArrayList<>();

    HuntSteps(List<String> all) {
        suspects = new ArrayList<>(all);
        size = half();
    }

    private int half() {
        return (suspects.size() + 1) / 2;
    }

    private String found;

    /** The shaders to leave out now. */
    List<String> test() {
        if (found != null) return new ArrayList<>();
        return new ArrayList<>(suspects.subList(0, Math.min(size, suspects.size())));
    }

    int remaining() {
        return suspects.size();
    }

    /** The answer once a single shader left out made the defect disappear, else null. */
    String found() {
        return found;
    }

    private void remember() {
        history.add(new ArrayList<>(suspects));
        sizes.add(size);
    }

    void gone() {
        remember();
        List<String> tested = test();
        if (tested.size() == 1) found = tested.get(0);
        suspects = tested;
        size = half();
    }

    void stillThere() {
        remember();
        suspects.subList(0, Math.min(size, suspects.size())).clear();
        size = half();
    }

    /** The screen is unreadable: leave out fewer at once, or put an essential shader last. */
    void cannotSee() {
        remember();
        if (size > 1) size /= 2;
        else if (suspects.size() > 1) suspects.add(suspects.remove(0));
    }

    void undo() {
        if (history.isEmpty()) return;
        suspects = history.remove(history.size() - 1);
        size = sizes.remove(sizes.size() - 1);
        found = null;
    }
}
