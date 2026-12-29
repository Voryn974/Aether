package org.aetherstudio.health;

import android.app.Activity;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.util.TypedValue;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** Native controls, system font scaling and a day/night palette. */
final class Layout {
    private final Activity activity;
    private final int text;
    private final int muted;
    private final int surface;
    private final int field;
    private final int accent;
    private final int ink;
    final ScrollView scroll;
    final LinearLayout page;

    private static boolean dark(Activity activity) {
        return (activity.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
            == Configuration.UI_MODE_NIGHT_YES;
    }

    static void prepare(Activity activity) {
        activity.setTheme(dark(activity) ? android.R.style.Theme_Material_NoActionBar
                                         : android.R.style.Theme_Material_Light_NoActionBar);
        activity.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
    }

    Layout(Activity activity, String title) {
        this.activity = activity;
        boolean night = dark(activity);
        int background = night ? 0xff10121b : 0xfff2f3fb;
        text = night ? 0xfff4f5ff : 0xff191d32;
        muted = night ? 0xffb9bfd3 : 0xff505970;
        surface = night ? 0xff1c2031 : 0xffffffff;
        field = night ? 0xff2b3149 : 0xffe9eafa;
        accent = night ? 0xffb9adff : 0xff5640b2;
        ink = night ? 0xff16152c : 0xffffffff;
        activity.getWindow().setStatusBarColor(background);
        activity.getWindow().setNavigationBarColor(background);
        scroll = new ScrollView(activity);
        scroll.setBackgroundColor(background);
        scroll.setSaveFromParentEnabled(false);
        scroll.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        scroll.setImportantForContentCapture(View.IMPORTANT_FOR_CONTENT_CAPTURE_NO_EXCLUDE_DESCENDANTS);
        page = new LinearLayout(activity);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(20), dp(28), dp(20), dp(36));
        scroll.addView(page);
        activity.setContentView(scroll);
        TextView brand = label(page, "AETHER   /   HEALTH", 12, true);
        brand.setLetterSpacing(0.08f);
        brand.setTextColor(accent);
        label(page, title, 27, true);
    }

    int dp(int value) {
        return Math.round(activity.getResources().getDisplayMetrics().density * value);
    }

    private GradientDrawable shape(int color, float radius) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setColor(color);
        drawable.setCornerRadius(radius);
        return drawable;
    }

    private void add(LinearLayout parent, View child, int top) {
        boolean row = parent.getOrientation() == LinearLayout.HORIZONTAL;
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
            row ? 0 : ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT, row ? 1f : 0f);
        params.topMargin = dp(top);
        if (row && parent.getChildCount() > 0) params.setMarginStart(dp(8));
        parent.addView(child, params);
    }

    LinearLayout card(String heading) {
        LinearLayout layout = new LinearLayout(activity);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setBackground(shape(surface, dp(19)));
        layout.setPadding(dp(16), dp(9), dp(16), dp(16));
        add(page, layout, 15);
        label(layout, heading, 17, true);
        return layout;
    }

    LinearLayout row(LinearLayout parent) {
        LinearLayout layout = new LinearLayout(activity);
        layout.setOrientation(LinearLayout.HORIZONTAL);
        add(parent, layout, 0);
        return layout;
    }

    TextView label(LinearLayout parent, String value, int size, boolean strong) {
        TextView view = new TextView(activity);
        view.setText(value);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, size);
        view.setTextColor(strong ? text : muted);
        view.setLineSpacing(0, 1.13f);
        if (strong) view.setTypeface(Typeface.DEFAULT_BOLD);
        add(parent, view, 7);
        return view;
    }

    TextView description(LinearLayout parent, String value) {
        return label(parent, value, 14, false);
    }

    CheckBox checkbox(LinearLayout parent, String title) {
        CheckBox control = new CheckBox(activity);
        control.setText(title);
        control.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        control.setTextColor(text);
        control.setButtonTintList(ColorStateList.valueOf(accent));
        control.setMinHeight(dp(48));
        add(parent, control, 0);
        return control;
    }

    Button button(LinearLayout parent, String title, boolean primary, View.OnClickListener action) {
        Button button = new Button(activity);
        button.setAllCaps(false);
        button.setText(title);
        button.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        button.setTextColor(primary ? ink : text);
        button.setTypeface(Typeface.DEFAULT_BOLD);
        button.setMinHeight(dp(49));
        button.setPadding(dp(6), dp(9), dp(6), dp(9));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x328888bb),
            shape(primary ? accent : field, dp(12)), null));
        button.setOnClickListener(action);
        add(parent, button, 11);
        return button;
    }
}
