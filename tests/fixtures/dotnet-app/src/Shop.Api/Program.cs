using Shop.Data;

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddSingleton(new OrderRepository(builder.Configuration.GetConnectionString("Shop") ?? ""));
var app = builder.Build();

// No authorization on an endpoint that returns customer orders.
app.MapGet("/orders/{customer}", (string customer, OrderRepository repo) =>
{
    Thread.Sleep(2000); // blocking call inside a request handler
    return Newtonsoft.Json.JsonConvert.SerializeObject(repo.ByCustomerDapper(customer));
});

app.Run();

public partial class Program { }
