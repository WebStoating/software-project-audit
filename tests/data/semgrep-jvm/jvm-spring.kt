import org.springframework.security.config.annotation.web.builders.HttpSecurity
import org.springframework.security.config.annotation.web.invoke

class Config {
    fun chain(http: HttpSecurity) {
        http {
            // ruleid: jvm-spring-csrf-disabled-kotlin
            csrf { disable() }
            // ok: jvm-spring-csrf-disabled-kotlin
            csrf { ignoringRequestMatchers("/webhook") }
            authorizeHttpRequests {
                // ruleid: jvm-spring-permit-all-kotlin
                authorize(anyRequest, permitAll)
                // ok: jvm-spring-permit-all-kotlin
                authorize("/public/**", permitAll)
            }
        }
    }
}
