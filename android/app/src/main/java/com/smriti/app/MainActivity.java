package com.smriti.app;

import android.content.Intent;
import android.content.IntentSender;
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
        // CRITICAL: Register plugin BEFORE super.onCreate() for Capacitor 5
        registerPlugin(SocialLoginPlugin.class);
        
        super.onCreate(savedInstanceState);
    }

    @Override
    public void IHaveModifiedTheMainActivityForTheUseWithSocialLoginPlugin() {
        // marker method
    }

    // Launcher that handles IntentSender results (used when plugin calls startIntentSenderForResult)
    private final ActivityResultLauncher<IntentSenderRequest> intentSenderLauncher =
        registerForActivityResult(
            new ActivityResultContracts.StartIntentSenderForResult(),
            (ActivityResult result) -> {
                // result.getData() can be null for some flows; handle gracefully
                Intent data = result.getData();
                // Use the plugin handler; map to Google's request code range
                // We forward the base request code so plugin can route by its fututeIndex logic.
                handleGoogleIntent(GoogleProvider.REQUEST_AUTHORIZE_GOOGLE_MIN, data);
            }
        );

    // Legacy onActivityResult (kept for backward compatibility)
    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);

        if (data != null &&
            requestCode >= GoogleProvider.REQUEST_AUTHORIZE_GOOGLE_MIN &&
            requestCode < GoogleProvider.REQUEST_AUTHORIZE_GOOGLE_MAX) {
            handleGoogleIntent(requestCode, data);
        }
    }

    // Shared handler that calls the plugin instance
    private void handleGoogleIntent(int requestCode, Intent data) {
        PluginHandle pluginHandle = getBridge().getPlugin("SocialLogin");
        if (pluginHandle != null) {
            SocialLoginPlugin plugin = (SocialLoginPlugin) pluginHandle.getInstance();
            if (plugin != null) {
                // Some plugin variants expect the Activity as an extra param; try both if available
                try {
                    plugin.handleGoogleLoginIntent(requestCode, data, this);
                } catch (NoSuchMethodError e) {
                    // fallback to older signature without Activity
                    plugin.handleGoogleLoginIntent(requestCode, data);
                } catch (Throwable t) {
                    // defensive logging
                    android.util.Log.e("SmritiLogin", "handleGoogleIntent error: " + t.getMessage(), t);
                }
            } else {
                android.util.Log.w("SmritiLogin", "SocialLoginPlugin instance is null");
            }
        } else {
            android.util.Log.w("SmritiLogin", "SocialLogin plugin handle not found");
        }
    }
}
