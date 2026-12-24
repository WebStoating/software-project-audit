using System.Data.Linq;
using Dapper;
using LinqToDB;
using LinqToDB.Data;
using Microsoft.Data.SqlClient;
using Microsoft.EntityFrameworkCore;

public class Samples
{
    public void EfCore(ShopContext db, string id)
    {
        // ruleid: csharp-sqli-efcore-raw
        db.Orders.FromSqlRaw("SELECT * FROM Orders WHERE Id = " + id).ToList();
        // ruleid: csharp-sqli-efcore-raw
        db.Database.ExecuteSqlRaw($"DELETE FROM Orders WHERE Id = {id}");
        // ruleid: csharp-sqli-efcore-raw
        db.Database.ExecuteSqlRawAsync(string.Format("DELETE FROM Orders WHERE Id = {0}", id));
        // ruleid: csharp-sqli-efcore-raw
        db.Database.SqlQueryRaw<int>("SELECT Id FROM Orders WHERE Customer = '" + id + "'");
        // ok: csharp-sqli-efcore-raw
        db.Orders.FromSqlRaw("SELECT * FROM Orders WHERE Id = {0}", id).ToList();
        // ok: csharp-sqli-efcore-raw
        db.Orders.FromSql($"SELECT * FROM Orders WHERE Id = {id}").ToList();
        // ok: csharp-sqli-efcore-raw
        db.Orders.FromSqlInterpolated($"SELECT * FROM Orders WHERE Id = {id}").ToList();
        // ok: csharp-sqli-efcore-raw
        db.Database.ExecuteSqlInterpolated($"DELETE FROM Orders WHERE Id = {id}");
    }

    public void Ef6(LegacyContext db, string id)
    {
        // ruleid: csharp-sqli-ef6-raw
        db.Database.SqlQuery<Order>("SELECT * FROM Orders WHERE Id = " + id);
        // ruleid: csharp-sqli-ef6-raw
        db.Database.ExecuteSqlCommand(String.Format("DELETE FROM Orders WHERE Id = {0}", id));
        // ok: csharp-sqli-ef6-raw
        db.Database.SqlQuery<Order>("SELECT * FROM Orders WHERE Id = @p0", id);
    }

    public void DapperCalls(SqlConnection conn, string id)
    {
        // ruleid: csharp-sqli-dapper
        conn.Query<Order>($"SELECT * FROM Orders WHERE Id = '{id}'");
        // ruleid: csharp-sqli-dapper
        conn.Execute("DELETE FROM Orders WHERE Id = " + id);
        // ruleid: csharp-sqli-dapper
        conn.QueryFirstOrDefaultAsync<Order>(string.Concat("SELECT * FROM Orders WHERE Id = ", id));
        // ruleid: csharp-sqli-dapper
        conn.ExecuteScalar<int>(string.Format("SELECT COUNT(*) FROM Orders WHERE Id = {0}", id));
        // ok: csharp-sqli-dapper
        conn.Query<Order>("SELECT * FROM Orders WHERE Id = @id", new { id });
        // ok: csharp-sqli-dapper
        conn.Execute("DELETE FROM Orders WHERE Id = @id", new { id });
    }

    public void LinqToSql(DataContext ctx, string id)
    {
        // ruleid: csharp-sqli-linq-to-sql
        ctx.ExecuteQuery<Order>(string.Format("SELECT * FROM Orders WHERE Id = '{0}'", id));
        // ruleid: csharp-sqli-linq-to-sql
        ctx.ExecuteCommand("DELETE FROM Orders WHERE Id = " + id);
        // ok: csharp-sqli-linq-to-sql
        ctx.ExecuteQuery<Order>("SELECT * FROM Orders WHERE Id = {0}", id);
    }

    public void Linq2Db(DataConnection db, string id)
    {
        // ruleid: csharp-sqli-linq2db
        db.Query<Order>("SELECT * FROM Orders WHERE Id = " + id).ToList();
        // ruleid: csharp-sqli-linq2db
        db.Execute($"DELETE FROM Orders WHERE Id = {id}");
        // ruleid: csharp-sqli-linq2db
        db.SetCommand("DELETE FROM Orders WHERE Id = " + id).Execute();
        // ok: csharp-sqli-linq2db
        db.FromSql<Order>($"SELECT * FROM Orders WHERE Id = {id}").ToList();
        // ok: csharp-sqli-linq2db
        db.Query<Order>("SELECT * FROM Orders WHERE Id = @id", new DataParameter("id", id)).ToList();
    }

    public void AdoNet(SqlConnection conn, string id)
    {
        // ruleid: csharp-sqli-adonet
        var a = new SqlCommand("SELECT * FROM Orders WHERE Id = " + id, conn);
        var cmd = conn.CreateCommand();
        // ruleid: csharp-sqli-adonet
        cmd.CommandText = $"SELECT * FROM Orders WHERE Id = {id}";
        // ok: csharp-sqli-adonet
        var b = new SqlCommand("SELECT * FROM Orders WHERE Id = @id", conn);
        // ok: csharp-sqli-adonet
        cmd.CommandText = "SELECT * FROM Orders WHERE Id = @id";
    }
}
