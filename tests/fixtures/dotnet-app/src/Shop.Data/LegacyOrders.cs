#if NETFRAMEWORK
using System.Data.Linq;

namespace Shop.Data;

// LINQ to SQL code kept from the .NET Framework version of the shop.
public class LegacyOrders
{
    public IEnumerable<Order> ByCustomer(DataContext ctx, string customer) =>
        ctx.ExecuteQuery<Order>(string.Format("SELECT * FROM Orders WHERE Customer = '{0}'", customer));

    public IEnumerable<Order> ByCustomerSafe(DataContext ctx, string customer) =>
        ctx.ExecuteQuery<Order>("SELECT * FROM Orders WHERE Customer = {0}", customer);
}
#endif
