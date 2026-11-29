package app.soshuhen.ui

/** The twelve original faces, bundled with the app; the server stores the key. */
val ORIGINAL_AVATARS: List<String> = (1..12).map { "avatar-${it.toString().padStart(2, '0')}" }

/** Where a profile's face is drawn from. */
sealed interface AvatarSource {
    data class Bundled(val key: String) : AvatarSource

    data class Remote(val url: String) : AvatarSource
}

// The same shape the server's catalogue uses; anything else never becomes a URL.
private val CHARACTER_KEY = Regex("^char-\\d+$")

fun avatarSource(key: String, baseUrl: String?): AvatarSource = when {
    key in ORIGINAL_AVATARS -> AvatarSource.Bundled(key)
    // A character comes from the server's own cache, never from AniList; with no
    // server known yet, a face still shows rather than an empty circle.
    CHARACTER_KEY.matches(key) && !baseUrl.isNullOrBlank() ->
        AvatarSource.Remote("${baseUrl.trimEnd('/')}/api/avatars/$key/image")
    else -> AvatarSource.Bundled(ORIGINAL_AVATARS.first())
}
