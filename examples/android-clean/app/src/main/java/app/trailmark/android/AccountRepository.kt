package app.trailmark.android

import java.net.HttpURLConnection
import java.net.URL

class AccountRepository {
    private val base = "https://api.trailmark-notes.app/v1"

    fun signUp(email: String, password: String) {
        request("POST", "$base/users")
    }

    fun deleteAccount() {
        request("DELETE", "$base/me")
    }

    private fun request(method: String, url: String) {
        val connection = URL(url).openConnection() as HttpURLConnection
        connection.requestMethod = method
        connection.responseCode
    }
}
