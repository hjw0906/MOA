package com.moa.agent

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import com.moa.agent.ui.MoaAppScreen
import com.moa.agent.ui.MoaTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MoaTheme {
                MoaAppScreen()
            }
        }
    }
}
