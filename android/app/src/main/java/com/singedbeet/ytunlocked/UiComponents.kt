package com.singedbeet.ytunlocked

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.BugReport
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage

@Composable
fun BubbleChip(
    title: String,
    subtitle: String? = null,
    selected: Boolean,
    enabled: Boolean = true,
    accentStart: Color,
    accentEnd: Color,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val scale by animateFloatAsState(
        targetValue = if (selected && enabled) 1.045f else 1.0f,
        animationSpec = spring(
            dampingRatio = Spring.DampingRatioMediumBouncy,
            stiffness = Spring.StiffnessMediumLow,
        ),
        label = "chipScale",
    )
    val liftDp by animateDpAsState(
        targetValue = if (selected && enabled) (-3).dp else 0.dp,
        animationSpec = spring(
            dampingRatio = Spring.DampingRatioMediumBouncy,
            stiffness = Spring.StiffnessMediumLow,
        ),
        label = "chipLift",
    )
    val borderCol by animateColorAsState(
        targetValue = when {
            !enabled -> Color(0xFF1A2230)
            selected -> Color.White.copy(alpha = 0.65f)
            else -> YTColors.BorderMuted
        },
        label = "chipBorder",
    )

    val bgBrush = when {
        !enabled -> Brush.linearGradient(listOf(Color(0xFF0E131D), Color(0xFF0B0F17)))
        selected -> Brush.linearGradient(listOf(accentStart, accentEnd))
        else -> Brush.linearGradient(listOf(Color(0xFF181F2C), Color(0xFF111722)))
    }

    Surface(
        modifier = modifier
            .scale(scale)
            .offset(y = liftDp)
            .clip(RoundedCornerShape(14.dp))
            .clickable(enabled = enabled, onClick = onClick),
        shape = RoundedCornerShape(14.dp),
        border = BorderStroke(if (selected && enabled) 1.5.dp else 1.dp, borderCol),
        color = Color.Transparent,
    ) {
        Column(
            modifier = Modifier
                .background(bgBrush)
                .padding(horizontal = 10.dp, vertical = if (subtitle != null) 8.dp else 10.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                text = title,
                color = if (enabled) (if (selected) Color.White else Color(0xFFCBD5E1)) else YTColors.TextMuted,
                fontSize = 12.5.sp,
                fontWeight = FontWeight.Bold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (subtitle != null) {
                Text(
                    text = subtitle,
                    color = if (enabled) (if (selected) Color(0xFFE2E8F0) else YTColors.TextSecondary) else Color(0xFF334155),
                    fontSize = 10.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}

const val GITHUB_REPO_URL =
    "https://github.com/Oajdeeptturbo/Youtube-Video-downloader-free-YtUnlocked"

fun openExternalUrl(context: Context, url: String) {
    runCatching {
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(intent)
    }
}

@Composable
fun BetaNoticeBanner(onDismiss: () -> Unit) {
    val context = LocalContext.current
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(12.dp),
        color = Color(0xFF191318),
        border = BorderStroke(1.dp, Color(0xFF5B2B2B)),
    ) {
        Row(
            modifier = Modifier.padding(start = 10.dp, top = 7.dp, bottom = 7.dp, end = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Surface(
                        shape = RoundedCornerShape(6.dp),
                        color = Color(0xFF452B0B),
                        border = BorderStroke(1.dp, YTColors.GoldDark),
                    ) {
                        Text(
                            text = "SOLO BETA",
                            color = Color(0xFFFCD34D),
                            fontSize = 9.5.sp,
                            fontWeight = FontWeight.ExtraBold,
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                        )
                    }
                    Spacer(Modifier.width(7.dp))
                    Text(
                        text = "This is a solo project and may have some bugs. Please report any issues on GitHub.",
                        color = Color(0xFFE2E8F0),
                        fontSize = 11.sp,
                        lineHeight = 14.sp,
                        modifier = Modifier.weight(1f),
                    )
                }
                Surface(
                    shape = RoundedCornerShape(8.dp),
                    color = Color(0xFF102030),
                    border = BorderStroke(1.dp, YTColors.CyanDark),
                    modifier = Modifier.clickable { openExternalUrl(context, GITHUB_REPO_URL) },
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Default.BugReport,
                            contentDescription = null,
                            tint = YTColors.Cyan,
                            modifier = Modifier.size(13.dp),
                        )
                        Spacer(Modifier.width(5.dp))
                        Text(
                            text = "Go to GitHub Page • Report Bug ↗",
                            color = YTColors.Cyan,
                            fontSize = 10.5.sp,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                }
            }
            IconButton(onClick = onDismiss, modifier = Modifier.size(28.dp)) {
                Icon(Icons.Default.Close, contentDescription = "Dismiss", tint = YTColors.TextSecondary, modifier = Modifier.size(16.dp))
            }
        }
    }
}

@Composable
fun GradientProgressBar(fraction: Float, modifier: Modifier = Modifier) {
    val animated by animateFloatAsState(targetValue = fraction.coerceIn(0f, 1f), label = "progBar")
    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(10.dp)
            .clip(RoundedCornerShape(6.dp))
            .background(Color(0xFF161D2B))
    ) {
        if (animated > 0.01f) {
            Box(
                modifier = Modifier
                    .fillMaxWidth(animated)
                    .height(10.dp)
                    .clip(RoundedCornerShape(6.dp))
                    .background(
                        Brush.horizontalGradient(
                            listOf(YTColors.Crimson, YTColors.Gold, YTColors.Cyan)
                        )
                    )
            )
        }
    }
}

@Composable
fun VideoThumbnail(url: String, modifier: Modifier = Modifier) {
    AsyncImage(
        model = url,
        contentDescription = null,
        contentScale = ContentScale.Crop,
        modifier = modifier
            .clip(RoundedCornerShape(10.dp))
            .background(Color(0xFF0A0D13)),
    )
}
