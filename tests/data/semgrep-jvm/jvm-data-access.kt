import jakarta.persistence.EntityManager
import org.jooq.impl.DSL
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.r2dbc.core.DatabaseClient
import java.sql.Connection

class Samples(private val jdbc: JdbcTemplate, private val db: DatabaseClient, private val em: EntityManager) {
    fun jdbc(conn: Connection, c: String) {
        // ruleid: jvm-sqli-jdbc
        conn.createStatement().executeQuery("SELECT * FROM orders WHERE customer = '$c'")
        // ruleid: jvm-sqli-jdbc
        conn.prepareStatement("SELECT * FROM orders WHERE customer = '" + c + "'")
        // ok: jvm-sqli-jdbc
        conn.prepareStatement("SELECT * FROM orders WHERE customer = ?").apply { setString(1, c) }
    }

    fun template(c: String) {
        // ruleid: jvm-sqli-jdbc
        jdbc.queryForList("SELECT id FROM orders WHERE customer = '$c'", String::class.java)
        // ruleid: jvm-sqli-jdbc
        jdbc.update("DELETE FROM orders WHERE customer = '${c.trim()}'")
        // ok: jvm-sqli-jdbc
        jdbc.queryForList("SELECT id FROM orders WHERE customer = ?", String::class.java, c)
    }

    fun jpa(c: String) {
        // ruleid: jvm-sqli-jpa
        em.createQuery("SELECT o FROM Order o WHERE o.customer = '$c'").resultList
        // ruleid: jvm-sqli-jpa
        em.createNativeQuery("SELECT * FROM orders WHERE customer = '%s'".format(c)).resultList
        // ok: jvm-sqli-jpa
        em.createQuery("SELECT o FROM Order o WHERE o.customer = :c").setParameter("c", c).resultList
    }

    fun jooq(c: String) {
        // ruleid: jvm-sqli-jooq-kotlin
        DSL.condition("customer = '$c'")
        // ok: jvm-sqli-jooq-kotlin
        DSL.field("customer").eq(c)
    }

    fun r2dbc(c: String) {
        // ruleid: jvm-sqli-r2dbc-kotlin
        db.sql("SELECT id FROM orders WHERE customer = '$c'").fetch().all()
        // ok: jvm-sqli-r2dbc-kotlin
        db.sql("SELECT id FROM orders WHERE customer = :c").bind("c", c).fetch().all()
    }

    fun exposed(c: String) = transaction {
        // ruleid: jvm-sqli-exposed
        exec("SELECT id FROM orders WHERE customer = '$c'") { it.next() }
        // ok: jvm-sqli-exposed
        exec("SELECT id FROM orders WHERE customer = ?", args = listOf(VarCharColumnType() to c)) { it.next() }
    }
}

interface KotlinMapper {
    // ruleid: jvm-sqli-mybatis-annotation
    @Select("SELECT * FROM orders WHERE customer = '\${customer}'")
    fun unsafe(customer: String): List<Any>

    // ok: jvm-sqli-mybatis-annotation
    @Select("SELECT * FROM orders WHERE customer = #{customer}")
    fun safe(customer: String): List<Any>
}
