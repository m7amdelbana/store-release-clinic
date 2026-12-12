package app.trailmark.android

import android.app.Activity
import android.os.Bundle

class MainActivity : Activity() {
    private val accounts = AccountRepository()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
    }

    fun onSignUpClicked(email: String, password: String) {
        accounts.signUp(email, password)
    }

    fun onDeleteAccountClicked() {
        accounts.deleteAccount()
    }
}
