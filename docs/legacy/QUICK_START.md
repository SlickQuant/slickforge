# SlickForge Quick Start Guide ⚒️

## Welcome to SlickForge!

**From Slick Quant LLC** - This guide will help you start forging alpha with multi-agent intelligence in just 15 minutes.

---

## Prerequisites

- Python 3.10 or higher
- 8GB RAM minimum (16GB recommended)
- API keys:
  - OpenAI API key
  - Alpaca API key (for paper trading)
  - Optional: Alpha Vantage, Polygon.io

---

## Installation (5 minutes)

### Step 1: Clone and Install

```bash
# Clone repository
git clone https://github.com/slickquant/slickforge.git
cd slickforge

# Create virtual environment
conda create -n slickforge python=3.10
conda activate slickforge

# Install dependencies
pip install -r requirements.txt

# Or install via pip
pip install slickforge
```

### Step 2: Configure API Keys

```bash
# Copy example environment file
cp .env.example .env

# Edit with your favorite editor
nano .env
```

Add your API keys:

```bash
# .env file
OPENAI_API_KEY=sk-your-key-here
ALPACA_API_KEY=your-alpaca-key
ALPACA_SECRET_KEY=your-alpaca-secret

# Optional
ALPHA_VANTAGE_API_KEY=your-av-key
POLYGON_API_KEY=your-polygon-key
```

### Step 3: Verify Installation

```bash
# Run system check
python scripts/verify_installation.py
```

Expected output:
```
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║              ╔═══════════╗                                   ║
║             ╱║  SLICK    ║╲   SlickForge v1.0.0            ║
║            ╱ ║  FORGE    ║ ╲  From Slick Quant LLC         ║
║           ╱  ╚═══════════╝  ╲                               ║
║          ╱____═══════════════___╲                            ║
║               ~~~~~~~~~~~~~~~                                ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝

✓ Python 3.10.8
✓ Dependencies installed
✓ OpenAI API key configured
✓ Alpaca API key configured
✓ Data directory created

SlickForge is ready! ⚒️
```

---

## Your First Strategy (10 minutes)

### Example 1: Simple Technical Analysis

Create a file `my_first_strategy.py`:

```python
from slickforge import SlickForge
from slickforge.agents.supervisor import SupervisorAgent

# Initialize SlickForge
forge = SlickForge()

# Create supervisor
supervisor = forge.create_supervisor()

# Analyze a stock
result = supervisor.execute({
    'objective': 'Analyze AAPL and provide trading recommendation',
    'ticker': 'AAPL',
    'timeframe': '1D',
    'analysis_types': ['technical', 'fundamental', 'sentiment']
})

# Print recommendation
print(f"\n{'='*60}")
print(f"SlickForge Recommendation for {result['ticker']}")
print(f"{'='*60}")
print(f"Decision: {result['decision']['action']}")
print(f"Confidence: {result['decision']['confidence']:.2%}")
print(f"Entry Price: ${result['decision']['entry_price']:.2f}")
print(f"Stop Loss: ${result['decision']['stop_loss']:.2f}")
print(f"Take Profit: ${result['decision']['take_profit']:.2f}")
print(f"\nReasoning:")
print(result['decision']['reasoning'])
print(f"{'='*60}\n")
```

Run it:

```bash
python my_first_strategy.py
```

### Example 2: Multi-Agent Debate

```python
from slickforge.agents.research.debate_system import DebateSystem

# Create debate system
debate = DebateSystem(max_rounds=3)

# Conduct bull vs bear debate
decision = debate.conduct_debate(
    ticker='NVDA',
    context={
        'price': 875.28,
        'recent_news': 'Strong Q4 earnings beat',
        'sector': 'Technology - Semiconductors'
    }
})

print(f"\nDebate Conclusion:")
print(f"Bullish Score: {decision['bullish_score']}/10")
print(f"Bearish Score: {decision['bearish_score']}/10")
print(f"Consensus: {decision['consensus']}")
print(f"Recommended Action: {decision['action']}")
```

### Example 3: Backtest a Strategy

```bash
# Run backtest using CLI
slickforge backtest \
    --strategy MovingAverageCrossover \
    --ticker AAPL \
    --start-date 2020-01-01 \
    --end-date 2024-12-31 \
    --initial-capital 100000
```

Expected output:

```
╔══════════════════════════════════════════════════════════════╗
║                   BACKTEST RESULTS                           ║
║                   SlickForge Crucible                        ║
╚══════════════════════════════════════════════════════════════╝

Strategy: MovingAverageCrossover
Ticker: AAPL
Period: 2020-01-01 to 2024-12-31
Initial Capital: $100,000

┌────────────────────────────────────────────────────────────┐
│ Performance Metrics                                        │
├────────────────────────────────────────────────────────────┤
│ Total Return:           147.3%                             │
│ Annual Return:          25.1%                              │
│ Sharpe Ratio:           2.14                               │
│ Sortino Ratio:          3.28                               │
│ Max Drawdown:          -18.5%                              │
│ Win Rate:               62.3%                              │
│ Profit Factor:          2.41                               │
│ Total Trades:           89                                 │
└────────────────────────────────────────────────────────────┘

[Chart visualization would appear here]

✓ Results saved to: backtests/results_20250125_143022.html
```

---

## Explore the Products

### SlickForge Anvil (Core Framework)

The foundation - multi-agent orchestration:

```python
from slickforge.agents.perception import MarketDataAgent
from slickforge.agents.analysis import TechnicalAnalyst

# Create agents
market_agent = MarketDataAgent()
tech_analyst = TechnicalAnalyst()

# Fetch data
data = market_agent.execute({
    'ticker': 'AAPL',
    'period': '1mo',
    'interval': '1h'
})

# Analyze
analysis = tech_analyst.execute({
    'ticker': 'AAPL',
    'data': data['output']
})

print(analysis['output']['signals'])
```

### SlickForge Studio (GUI)

Launch the web interface:

```bash
slickforge studio
```

Then open: `http://localhost:8501`

The Studio provides:
- Visual strategy builder
- Real-time backtesting
- Agent configuration
- Performance dashboards

### SlickForge Foundry (Strategy Library)

Browse and use pre-built strategies:

```bash
# List available strategies
slickforge foundry list

# Clone a strategy
slickforge foundry clone --strategy MeanReversion --name MyMeanRev

# Customize and run
python strategies/MyMeanRev/strategy.py
```

### SlickForge CLI

Common commands:

```bash
# Get help
slickforge --help

# List available strategies
slickforge strategies list

# Create new strategy
slickforge strategies create --name MyStrategy

# Train RL agent
slickforge train \
    --algorithm PPO \
    --tickers AAPL,MSFT,GOOGL \
    --timesteps 100000

# Start paper trading
slickforge trade \
    --mode paper \
    --strategy MyStrategy

# View agent status
slickforge agents status

# Update market data
slickforge data update
```

---

## Understanding Agents

SlickForge uses specialized agent teams:

### 1. Perception Team
Gathers market data:

```python
from slickforge.agents.perception import (
    MarketDataAgent,
    NewsAgent,
    SentimentAgent
)

# Create agents
market = MarketDataAgent()
news = NewsAgent()
sentiment = SentimentAgent()

# Gather intelligence
market_data = market.execute({'ticker': 'AAPL'})
latest_news = news.execute({'ticker': 'AAPL', 'days': 7})
social_sentiment = sentiment.execute({'ticker': 'AAPL'})
```

### 2. Analysis Team
Analyzes markets:

```python
from slickforge.agents.analysis import (
    TechnicalAnalyst,
    FundamentalAnalyst,
    QuantAnalyst
)

# Create analysts
tech = TechnicalAnalyst()
fundamental = FundamentalAnalyst()
quant = QuantAnalyst()

# Conduct analysis
tech_analysis = tech.execute({'ticker': 'AAPL', 'data': market_data})
fund_analysis = fundamental.execute({'ticker': 'AAPL'})
quant_signals = quant.execute({'ticker': 'AAPL', 'data': market_data})
```

### 3. Research Team
Conducts research:

```python
from slickforge.agents.research import (
    BullishResearcher,
    BearishResearcher,
    StrategyDeveloper
)

# Create researchers
bull = BullishResearcher()
bear = BearishResearcher()

# Get perspectives
bull_case = bull.execute({'ticker': 'NVDA', 'context': analysis})
bear_case = bear.execute({'ticker': 'NVDA', 'context': analysis})
```

### 4. Execution Team
Makes trading decisions:

```python
from slickforge.agents.execution import (
    TraderAgent,
    RiskManager,
    PortfolioManager
)

# Create agents
trader = TraderAgent()
risk_mgr = RiskManager()

# Generate signal
signal = trader.execute({
    'ticker': 'AAPL',
    'context': {'analysis': analysis, 'research': research}
})

# Risk approval
approval = risk_mgr.execute({
    'recommendation': signal
})

if approval['output']['approved']:
    print(f"✓ Trade approved: {signal['output']['decision']}")
else:
    print(f"✗ Trade rejected: {approval['output']['reason']}")
```

---

## Configuration

### Basic Configuration

Edit `config/development.yaml`:

```yaml
# SlickForge Configuration

system:
  mode: development  # development, paper, production
  log_level: INFO
  company: Slick Quant LLC
  
llm:
  default_provider: openai
  models:
    deep_think: gpt-4o        # For complex analysis
    quick_think: gpt-4o-mini  # For fast decisions
  
rl:
  algorithms:
    - PPO
    - SAC
  training:
    total_timesteps: 10000
    
trading:
  broker: alpaca
  mode: paper
  risk_limits:
    max_position_size: 0.10
    max_leverage: 1.0
    daily_loss_limit: 0.05
```

---

## Common Workflows

### Workflow 1: Daily Market Analysis

```python
# daily_analysis.py
from slickforge import SlickForge

forge = SlickForge()
supervisor = forge.create_supervisor()

# Watchlist
tickers = ['AAPL', 'MSFT', 'GOOGL', 'NVDA', 'TSLA']

# Analyze each
for ticker in tickers:
    result = supervisor.execute({
        'objective': f'Analyze {ticker} for today',
        'ticker': ticker
    })
    
    # Email results (if configured)
    forge.email_report(result)
```

Schedule with cron:
```bash
# Run every weekday at 9:00 AM
0 9 * * 1-5 cd /path/to/slickforge && python daily_analysis.py
```

### Workflow 2: Strategy Development

```python
# 1. Create strategy
from slickforge.strategies import BaseStrategy

class MyStrategy(BaseStrategy):
    def generate_signals(self, data):
        if data['RSI'] < 30:
            return 'BUY'
        elif data['RSI'] > 70:
            return 'SELL'
        return 'HOLD'

# 2. Backtest in Crucible
from slickforge.backtesting import BacktestEngine

engine = BacktestEngine(
    strategy=MyStrategy(),
    ticker='AAPL',
    start_date='2020-01-01',
    end_date='2024-12-31'
)

results = engine.run()

# 3. Deploy
forge.deploy_strategy(MyStrategy(), mode='paper')
```

---

## Troubleshooting

### Issue: "OpenAI API key not found"

**Solution**: Ensure your `.env` file has the correct key:
```bash
OPENAI_API_KEY=sk-your-actual-key-here
```

### Issue: "Rate limit exceeded"

**Solution**: Add rate limiting in config:
```yaml
llm:
  rate_limits:
    requests_per_minute: 30
    retry_attempts: 3
    backoff_factor: 2
```

### Issue: "Data not found for ticker"

**Solution**: Check ticker symbol:
```python
from slickforge.data import DataManager

dm = DataManager()
availability = dm.check_availability('AAPL')
print(availability)
```

---

## Next Steps

### Learn More
- 📖 Read the [Architecture Guide](docs/ARCHITECTURE.md)
- 💻 Follow [Implementation Guide](docs/IMPLEMENTATION_GUIDE.md)
- 🎓 Watch [Tutorial Videos](https://slickforge.ai/tutorials)
- 💬 Join the [Discord Community](https://discord.gg/slickforge)

### Advanced Topics
- Building Custom Agents
- Multi-Strategy Portfolios
- Options Trading
- High-Frequency Strategies
- Production Deployment

### Contributing
- Check open issues on GitHub
- Read [CONTRIBUTING.md](CONTRIBUTING.md)
- Join community discussions
- Share your strategies in the Foundry

---

## Support

Need help? We're here:

- 🌐 Website: [slickforge.ai](https://slickforge.ai)
- 📧 Email: support@slickquant.com
- 💬 Discord: [Join our server](https://discord.gg/slickforge)
- 🐛 Issues: [GitHub Issues](https://github.com/slickquant/slickforge/issues)
- 📚 Docs: [slickforge.ai/docs](https://slickforge.ai/docs)

---

## Welcome to SlickForge! ⚒️

**From Slick Quant LLC** - You're now ready to start forging alpha with multi-agent intelligence.

> "Slick Intelligence. Forged Returns."

Happy forging! 🔥

---

*SlickForge Quick Start Guide v1.0*
*A Product of Slick Quant LLC*
