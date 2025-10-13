package com.smriti.app;

import android.content.Intent;
import android.os.Bundle;
import androidx.activity.result.ActivityResult;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.IntentSenderRequest;
import androidx.activity.result.contract.ActivityResultContracts;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.PluginHandle;

import ee.forgr.capacitor.social.login.GoogleProvider;
import ee.forgr.capacitor.social.login.SocialLoginPlugin;
import ee.forgr.capacitor.social.login.ModifiedMainActivityForSocialLoginPlugin;

public class MainActivity extends BridgeActivity implements ModifiedMainActivityForSocialLoginPlugin {

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(SocialLoginPlugin.class);
        super.onCreate(savedInstanceState);
    }

    @Override
    public void IHaveModifiedTheMainActivityForTheUseWithSocialLoginPlugin() {
        // Marker method - confirms MainActivity modification
    }

    // Launcher to handle IntentSender results (Android 12+)
    private final ActivityResultLauncher<IntentSenderRequest> intentSenderLauncher =
        registerForActivityResult(
            new ActivityResultContracts.StartIntentSenderForResult(),
            (ActivityResult result) -> {
                Intent data = result.getData();
                if (data != null) {
                    handleGoogleIntent(GoogleProvider.REQUEST_AUTHORIZE_GOOGLE_MIN, data);
                }
            }
        );

    // Legacy support for older startActivityForResult() flows
    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);

        if (data != null &&
            requestCode >= GoogleProvider.REQUEST_AUTHORIZE_GOOGLE_MIN &&
            requestCode < GoogleProvider.REQUEST_AUTHORIZE_GOOGLE_MAX) {
            handleGoogleIntent(requestCode, data);
        }
    }

    // Shared handler to route data back to the SocialLoginPlugin
    private void handleGoogleIntent(int requestCode, Intent data) {
        PluginHandle pluginHandle = getBridge().getPlugin("SocialLogin");
        if (pluginHandle != null) {
            SocialLoginPlugin plugin = (SocialLoginPlugin) pluginHandle.getInstance();
            if (plugin != null) {
                try {
                    plugin.handleGoogleLoginIntent(requestCode, data);
                } catch (Throwable t) {
                    android.util.Log.e("SmritiLogin", "Error in handleGoogleIntent: " + t.getMessage(), t);
                }
            } else {
                android.util.Log.w("SmritiLogin", "SocialLoginPlugin instance is null");
            }
        } else {
            android.util.Log.w("SmritiLogin", "SocialLogin plugin handle not found");
        }
    }
}
