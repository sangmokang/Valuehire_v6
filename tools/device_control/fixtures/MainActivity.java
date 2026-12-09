package kr.valueconnect.deviceprobe;

import android.app.Activity;
import android.os.Bundle;
import android.widget.*;

public class MainActivity extends Activity {
    private int count;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        TextView counter = new TextView(this);
        counter.setContentDescription("counter");
        counter.setText("0");
        Button button = new Button(this);
        button.setText("Increment");
        button.setContentDescription("increment");
        button.setOnClickListener(v -> counter.setText(Integer.toString(++count)));
        layout.addView(counter);
        layout.addView(button);
        setContentView(layout);
    }
}
