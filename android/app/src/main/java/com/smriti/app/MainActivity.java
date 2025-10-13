package com.smriti.app;

import android.content.Intent;
import android.os.Bundle;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginHandle;

import java.util.ArrayList;

import ee.forgr.capacitor.social.login.SocialLogin;

public class MainActivity extends BridgeActivity {
  @Override
  public void onCreate(Bundle savedInstanceState) {
    super.onCreate(savedInstanceState);

    this.init(savedInstanceState, new ArrayList<Class<? extends Plugin>>() {{
      add(SocialLogin.class);
    }});
  }

  @Override
  protected void onActivityResult(int requestCode, int resultCode, Intent data) {
      super.onActivityResult(requestCode, resultCode, data);
      PluginHandle plugin = getBridge().getPlugin("SocialLogin");
      if (plugin != null) {
          plugin.getInstance().handleOnActivityResult(requestCode, resultCode, data);
      }
  }
}
