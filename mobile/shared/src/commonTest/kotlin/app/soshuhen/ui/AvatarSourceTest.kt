package app.soshuhen.ui

import kotlin.test.Test
import kotlin.test.assertEquals

class AvatarSourceTest {
    @Test fun originalKeyIsBundled() =
        assertEquals(AvatarSource.Bundled("avatar-07"), avatarSource("avatar-07", "http://nas:8080"))

    @Test fun characterComesFromTheServer() =
        assertEquals(AvatarSource.Remote("http://nas:8080/api/avatars/char-40/image"), avatarSource("char-40", "http://nas:8080"))

    @Test fun trailingSlashOnTheAddressIsDropped() =
        assertEquals(AvatarSource.Remote("http://nas:8080/api/avatars/char-40/image"), avatarSource("char-40", "http://nas:8080/"))

    @Test fun characterWithoutAServerFallsBack() =
        assertEquals(AvatarSource.Bundled("avatar-01"), avatarSource("char-40", null))

    @Test fun malformedKeysFallBack() {
        assertEquals(AvatarSource.Bundled("avatar-01"), avatarSource("char-../x", "http://nas:8080"))
        assertEquals(AvatarSource.Bundled("avatar-01"), avatarSource("char-", "http://nas:8080"))
        assertEquals(AvatarSource.Bundled("avatar-01"), avatarSource("avatar-99", "http://nas:8080"))
    }
}
