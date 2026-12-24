using Dapper;
using LinqToDB;
using LinqToDB.Data;
using Microsoft.Data.SqlClient;

namespace Shop.Data;

public class OrderRepository
{
    private readonly string _connectionString;

    public OrderRepository(string connectionString) => _connectionString = connectionString;

    public IEnumerable<Order> ByCustomerDapper(string customer)
    {
        using var conn = new SqlConnection(_connectionString);
        return conn.Query<Order>($"SELECT * FROM Orders WHERE Customer = '{customer}'");
    }

    public IEnumerable<Order> ByCustomerDapperSafe(string customer)
    {
        using var conn = new SqlConnection(_connectionString);
        return conn.Query<Order>("SELECT * FROM Orders WHERE Customer = @customer", new { customer });
    }

    public List<Order> ByCustomerLinq2Db(DataConnection db, string customer) =>
        db.Query<Order>("SELECT * FROM Orders WHERE Customer = '" + customer + "'").ToList();

    public List<Order> ByCustomerLinq2DbSafe(DataConnection db, string customer) =>
        db.FromSql<Order>($"SELECT * FROM Orders WHERE Customer = {customer}").ToList();

    public int CountAdoNet(string customer)
    {
        using var conn = new SqlConnection(_connectionString);
        using var cmd = new SqlCommand("SELECT COUNT(*) FROM Orders WHERE Customer = '" + customer + "'", conn);
        conn.Open();
        return (int)cmd.ExecuteScalar();
    }

    public int CountAdoNetSafe(string customer)
    {
        using var conn = new SqlConnection(_connectionString);
        using var cmd = new SqlCommand("SELECT COUNT(*) FROM Orders WHERE Customer = @customer", conn);
        cmd.Parameters.AddWithValue("@customer", customer);
        conn.Open();
        return (int)cmd.ExecuteScalar();
    }

    public static decimal Total(IEnumerable<Order> orders) => orders.Sum(o => o.Total);
}
