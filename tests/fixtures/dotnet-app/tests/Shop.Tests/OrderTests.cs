using Shop.Data;
using Xunit;

namespace Shop.Tests;

public class OrderTests
{
    [Fact]
    public void Total_sums_orders()
    {
        var orders = new[] { new Order { Total = 2m }, new Order { Total = 3m } };
        Assert.Equal(5m, OrderRepository.Total(orders));
    }

    [Fact]
    public void Total_of_nothing_is_zero()
    {
        Assert.Equal(0m, OrderRepository.Total(Array.Empty<Order>()));
    }
}
