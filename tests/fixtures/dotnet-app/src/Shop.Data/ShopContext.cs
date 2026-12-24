using Microsoft.EntityFrameworkCore;

namespace Shop.Data;

public class ShopContext : DbContext
{
    public ShopContext(DbContextOptions<ShopContext> options) : base(options) { }

    public DbSet<Order> Orders => Set<Order>();

    public List<Order> ByCustomerUnsafe(string customer) =>
        Orders.FromSqlRaw("SELECT * FROM Orders WHERE Customer = '" + customer + "'").ToList();

    public List<Order> ByCustomerSafe(string customer) =>
        Orders.FromSql($"SELECT * FROM Orders WHERE Customer = {customer}").ToList();
}
