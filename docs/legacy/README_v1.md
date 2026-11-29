# SlickForge ⚒️
### Slick Intelligence. Forged Returns.
**A Product of Slick Quant LLC**

Multi-agent quantitative trading framework that combines smooth, efficient AI operations with precision-crafted strategies.

## 🌟 Overview

This framework synthesizes best practices from leading open-source projects:
- **AI Data Science Team**: Workflow orchestration and agent collaboration
- **TradingAgents**: Multi-agent decision-making and LLM-based trading
- **FinRobot**: AI agent platform with Financial Chain-of-Thought
- **FinRL**: Deep reinforcement learning for algorithmic trading

## 🏗️ Architecture Highlights

### Four-Layer Design
1. **Application Layer**: Live trading, backtesting, research tools
2. **Agent Orchestration**: Supervisor-led multi-agent coordination
3. **Intelligence Layer**: LLMs, RL engines, smart model scheduler
4. **Data & Infrastructure**: Market data, storage, broker integration

### Specialized Agent Teams
- **Perception Team**: Market data, news sentiment, social media, alternative data
- **Analysis Team**: Fundamental, technical, quantitative, macroeconomic analysts
- **Research Team**: Bullish/bearish researchers, strategy developers, ML engineers
- **Execution Team**: RL trader, risk manager, portfolio manager, order executor

## 🚀 Quick Start

### Installation

```bash
# Clone repository
git clone https://github.com/slickquant/slickforge.git
cd slickforge

# Create environment
conda create -n slickforge python=3.10
conda activate slickforge

# Install dependencies
pip install -r requirements.txt

# Or install via pip
pip install slickforge

# Set up API keys
cp .env.example .env
# Edit .env with your API keys
```

### Basic Usage

```python
from src.agents.supervisor import SupervisorAgent
from src.agents.registry import AgentRegistry
from src.utils.config import load_config

# Load configuration
config = load_config('config/development.yaml')

# Initialize agent registry
registry = AgentRegistry(config)

# Create supervisor
supervisor = SupervisorAgent(
    config=config.agents.supervisor,
    agent_registry=registry
)

# Execute trading task
result = supervisor.execute({
    'objective': 'Analyze NVDA and provide trading recommendation',
    'ticker': 'NVDA'
})

print(result['decision'])
```

### Run Backtest

```bash
python scripts/backtest_strategy.py \
    --ticker AAPL \
    --start-date 2020-01-01 \
    --end-date 2024-12-31 \
    --strategy ppo_trader
```

### Train RL Agent

```bash
python scripts/train_rl_agent.py \
    --algorithm PPO \
    --tickers AAPL,MSFT,GOOGL \
    --timesteps 100000
```

## 📊 Key Features

### Multi-Agent Collaboration
- **Supervisor Agent** orchestrates specialized teams
- **Smart Model Scheduler** optimizes LLM selection
- **Debate System** for balanced bull/bear perspectives

### Financial Chain-of-Thought
Structured reasoning for complex decisions:
1. Data gathering
2. Financial health assessment
3. Growth analysis
4. Valuation (DCF, comparables)
5. Risk identification
6. Synthesis & recommendation

### Reinforcement Learning
- Multiple algorithms: PPO, SAC, TD3, A2C
- Custom trading environments
- Multi-objective reward functions
- Ensemble strategies

### Risk Management
- Real-time position monitoring
- VaR and CVaR calculations
- Sector concentration limits
- Circuit breakers
- Dynamic position sizing

### Production-Ready
- Docker containerization
- PostgreSQL + InfluxDB storage
- MLflow model registry
- Prometheus monitoring
- Comprehensive logging

## 📁 Project Structure

```
slickforge/
├── src/
│   ├── agents/          # Agent implementations
│   ├── intelligence/    # LLM brain, RL engines
│   ├── data/           # Data management
│   ├── backtesting/    # Backtest engine
│   ├── trading/        # Live trading
│   └── utils/          # Utilities
├── config/             # Configuration files
├── tests/              # Test suite
├── notebooks/          # Jupyter notebooks
├── scripts/            # CLI scripts
└── docs/              # Documentation
```

## 📖 Documentation

- [Architecture Guide](docs/ARCHITECTURE.md) - System design and components
- [Implementation Guide](docs/IMPLEMENTATION_GUIDE.md) - Code examples and tutorials
- [API Reference](docs/API.md) - Detailed API documentation
- [Deployment Guide](docs/DEPLOYMENT.md) - Production deployment

## 🧪 Testing

```bash
# Run unit tests
pytest tests/unit/

# Run integration tests
pytest tests/integration/

# Run backtest validation
pytest tests/backtests/
```

## 📈 Performance Metrics

Track your strategies with comprehensive metrics:
- Sharpe Ratio
- Sortino Ratio
- Calmar Ratio
- Maximum Drawdown
- Win Rate
- Profit Factor
- Alpha & Beta

## 🔧 Configuration

Customize via YAML configs:

```yaml
# config/production.yaml
llm:
  default_provider: openai
  models:
    deep_think: gpt-4o
    quick_think: gpt-4o-mini

rl:
  algorithms: [PPO, SAC]
  training:
    total_timesteps: 100000

trading:
  broker: alpaca
  risk_limits:
    max_position_size: 0.10
    max_leverage: 1.5
```

## 🤝 Contributing

Contributions welcome! Please see [CONTRIBUTING.md](CONTRIBUTING.md).

## 📜 License

MIT License - see [LICENSE](LICENSE)

## ⚠️ Disclaimer

This framework is for educational and research purposes. Live trading involves significant financial risk. Always backtest thoroughly and consult with financial professionals before deploying real capital.

## 🙏 Acknowledgments

Built upon excellent open-source projects:
- [ai-data-science-team](https://github.com/business-science/ai-data-science-team)
- [TradingAgents](https://github.com/TauricResearch/TradingAgents)
- [FinRobot](https://github.com/AI4Finance-Foundation/FinRobot)
- [FinRL](https://github.com/AI4Finance-Foundation/FinRL)

## 📞 Support

- Documentation: [docs/](docs/)
- Issues: [GitHub Issues](https://github.com/your-org/quant-trading-framework/issues)
- Discussions: [GitHub Discussions](https://github.com/your-org/quant-trading-framework/discussions)

---

**Made with ❤️ for the quantitative trading community**
