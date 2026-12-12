package com.example.trailmark

import java.net.HttpURLConnection
import java.net.URL

class AccountRepository {
    private val base = "https://api.trailmark-notes.app/v1"

    fun signUp(email: String, password: String) {
        val connection = URL("$base/users").openConnection() as HttpURLConnection
        connection.requestMethod = "POST"
        connection.responseCode
    }
}
