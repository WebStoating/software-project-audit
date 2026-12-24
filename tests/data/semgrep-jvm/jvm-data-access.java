import org.jooq.DSLContext;
import org.jooq.impl.DSL;
import org.springframework.r2dbc.core.DatabaseClient;
import org.apache.ibatis.annotations.Select;

public class Samples {
    public void jooq(DSLContext ctx, String c) {
        // ruleid: jvm-sqli-jooq
        ctx.fetchCount(DSL.table("orders"), DSL.condition("customer = '" + c + "'"));
        // ruleid: jvm-sqli-jooq
        ctx.fetch("SELECT * FROM orders WHERE customer = '" + c + "'");
        // ruleid: jvm-sqli-jooq
        ctx.execute(String.format("DELETE FROM orders WHERE customer = '%s'", c));
        // ruleid: jvm-sqli-jooq
        DSL.field("price * " + c);
        // ok: jvm-sqli-jooq
        ctx.fetch("SELECT * FROM orders WHERE customer = ?", c);
        // ok: jvm-sqli-jooq
        ctx.fetchCount(DSL.table("orders"), DSL.field("customer").eq(c));
        // ok: jvm-sqli-jooq
        DSL.condition("customer = {0}", DSL.val(c));
    }

    public void r2dbc(DatabaseClient db, String c) {
        // ruleid: jvm-sqli-r2dbc
        db.sql("SELECT id FROM orders WHERE customer = '" + c + "'").fetch().all();
        // ok: jvm-sqli-r2dbc
        db.sql("SELECT id FROM orders WHERE customer = :c").bind("c", c).fetch().all();
    }
}

interface OrderMapper {
    // ruleid: jvm-sqli-mybatis-annotation
    @Select("SELECT * FROM orders WHERE customer = '${customer}'")
    java.util.List<Object> unsafe(String customer);

    // ok: jvm-sqli-mybatis-annotation
    @Select("SELECT * FROM orders WHERE customer = #{customer}")
    java.util.List<Object> safe(String customer);
}
