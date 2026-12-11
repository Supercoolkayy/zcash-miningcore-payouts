using System.Reflection;
using Autofac;
using AutoMapper;
using Miningcore;
using Miningcore.Blockchain;
using Miningcore.Configuration;
using Miningcore.Mining;
using Miningcore.Payments;
using Miningcore.Persistence.Postgres;
using Miningcore.Persistence.Postgres.Repositories;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NLog;

// Run one scheduler cycle against the configured wallet and database.
// Stratum runs in a separate Miningcore process during the NU7 test.
var directory = Path.GetFullPath(args[0]);
NBitcoin.Zcash.ZcashNetworks.Instance.EnsureRegistered(); // Program.PreFlightChecks
var cfg = JObject.Parse(File.ReadAllText(Path.Combine(directory, "cycle.json")));
var pool = cfg["pool"].ToObject<PoolConfig>();
pool.Template = JObject.Parse(File.ReadAllText(args[1]))["zcash"].ToObject<EquihashCoinTemplate>();
var cluster = new ClusterConfig { Pools = [pool], PaymentProcessing = new() { Enabled = true } };
LogManager.Setup().LoadConfiguration(b => b.ForLogger().FilterMinLevel(LogLevel.Trace).WriteToConsole());
var builder = new ContainerBuilder();
builder.RegisterInstance(cluster);
builder.RegisterModule<AutofacModule>();
builder.RegisterInstance(new MapperConfiguration(c => c.AddProfile<AutoMapperProfile>()).CreateMapper()).As<IMapper>();
builder.RegisterInstance(new PgConnectionFactory((string)cfg["db"])).AsImplementedInterfaces();
builder.RegisterAssemblyTypes(typeof(ShareRepository).Assembly)
    .Where(t => t.Namespace == typeof(ShareRepository).Namespace).AsImplementedInterfaces();
using var container = builder.Build();
var manager = container.Resolve<PayoutManager>();
const BindingFlags methods = BindingFlags.NonPublic | BindingFlags.Instance;
typeof(PayoutManager).GetMethod("AttachPool", methods)!.Invoke(manager, [new TestPool(pool)]);
await (Task)typeof(PayoutManager).GetMethod("ProcessPoolsAsync", methods)!.Invoke(manager, [CancellationToken.None])!;

class TestPool(PoolConfig config) : IMiningPool
{
    public PoolConfig Config => config;
    public PoolStats PoolStats => throw new NotSupportedException();
    public BlockchainStats NetworkStats => throw new NotSupportedException();
    public double ShareMultiplier => throw new NotSupportedException();
    public void Configure(PoolConfig pc, ClusterConfig cc) => throw new NotSupportedException();
    public double HashrateFromShares(double shares, double interval) => throw new NotSupportedException();
    public Task RunAsync(CancellationToken ct) => throw new NotSupportedException();
}
