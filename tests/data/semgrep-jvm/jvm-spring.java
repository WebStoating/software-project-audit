import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;

class Config {
    void chain(HttpSecurity http) throws Exception {
        // ruleid: jvm-spring-csrf-disabled
        http.csrf(AbstractHttpConfigurer::disable);
        // ruleid: jvm-spring-csrf-disabled
        http.csrf(c -> c.disable());
        // ok: jvm-spring-csrf-disabled
        http.csrf(c -> c.ignoringRequestMatchers("/webhook"));
        // ruleid: jvm-spring-permit-all
        http.authorizeHttpRequests(auth -> auth.requestMatchers("/**").permitAll());
        // ruleid: jvm-spring-permit-all
        http.authorizeHttpRequests(auth -> auth.anyRequest().permitAll());
        // ok: jvm-spring-permit-all
        http.authorizeHttpRequests(auth -> auth.requestMatchers("/public/**").permitAll().anyRequest().authenticated());
    }
}
