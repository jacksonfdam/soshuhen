package app.soshuhen.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.Dp
import app.soshuhen.resources.Res
import app.soshuhen.resources.avatar_01
import app.soshuhen.resources.avatar_02
import app.soshuhen.resources.avatar_03
import app.soshuhen.resources.avatar_04
import app.soshuhen.resources.avatar_05
import app.soshuhen.resources.avatar_06
import app.soshuhen.resources.avatar_07
import app.soshuhen.resources.avatar_08
import app.soshuhen.resources.avatar_09
import app.soshuhen.resources.avatar_10
import app.soshuhen.resources.avatar_11
import app.soshuhen.resources.avatar_12
import coil3.compose.AsyncImage
import org.jetbrains.compose.resources.DrawableResource
import org.jetbrains.compose.resources.painterResource

// Rasterised from frontend/public/avatars/*.svg, the art's one source; the
// server stores the key, and the web and the app draw the same face for it.
private val AVATARS: Map<String, DrawableResource> = mapOf(
    "avatar-01" to Res.drawable.avatar_01,
    "avatar-02" to Res.drawable.avatar_02,
    "avatar-03" to Res.drawable.avatar_03,
    "avatar-04" to Res.drawable.avatar_04,
    "avatar-05" to Res.drawable.avatar_05,
    "avatar-06" to Res.drawable.avatar_06,
    "avatar-07" to Res.drawable.avatar_07,
    "avatar-08" to Res.drawable.avatar_08,
    "avatar-09" to Res.drawable.avatar_09,
    "avatar-10" to Res.drawable.avatar_10,
    "avatar-11" to Res.drawable.avatar_11,
    "avatar-12" to Res.drawable.avatar_12,
)

/** The server this phone reads from, for avatars it serves; null before one is known. */
val LocalServerUrl = staticCompositionLocalOf<String?> { null }

@Composable
fun Avatar(avatar: String, name: String, size: Dp, modifier: Modifier = Modifier) {
    val shape = modifier.size(size).clip(CircleShape)
    when (val source = avatarSource(avatar, LocalServerUrl.current)) {
        is AvatarSource.Bundled -> Image(
            painter = painterResource(AVATARS.getValue(source.key)),
            contentDescription = name,
            modifier = shape,
        )
        // Through the app's singleton loader: its disk cache keeps a character
        // seen at home for the days away, and the first face covers the rest.
        is AvatarSource.Remote -> AsyncImage(
            model = source.url,
            contentDescription = name,
            placeholder = painterResource(Res.drawable.avatar_01),
            error = painterResource(Res.drawable.avatar_01),
            contentScale = ContentScale.Crop,
            modifier = shape,
        )
    }
}
