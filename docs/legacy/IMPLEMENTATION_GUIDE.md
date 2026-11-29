# Implementation Guide: Multi-Agent Quantitative Trading Framework

## Quick Start Guide

### Prerequisites
```bash
# Python 3.10+
python --version

# Create virtual environment
conda create -n quant_trading python=3.10
conda activate quant_trading
```

### Installation
```bash
# Core dependencies
pip install -r requirements.txt
```

**requirements.txt**:
```
# LLM & AI Agents
langchain==0.1.0
langgraph==0.0.20
openai==1.10.0
anthropic==0.18.0
autogen-agentchat==0.2.0

# Reinforcement Learning
stable-baselines3==2.2.1
gymnasium==0.29.1
tensorboard==2.15.1

# Market Data
yfinance==0.2.36
alpaca-py==0.15.0
pandas-ta==0.3.14b0

# Data Science
pandas==2.1.4
numpy==1.24.3
scikit-learn==1.4.0
scipy==1.11.4

# Backtesting
bt==0.2.9
vectorbt==0.25.8
pyfolio-reloaded==0.9.5

# Database
sqlalchemy==2.0.25
psycopg2-binary==2.9.9
influxdb-client==1.39.0
redis==5.0.1

# Visualization
matplotlib==3.8.2
plotly==5.18.0
seaborn==0.13.1

# Utilities
python-dotenv==1.0.0
pydantic==2.5.3
loguru==0.7.2
rich==13.7.0
typer==0.9.0

# Model Management
mlflow==2.10.0
feast==0.35.0

# Monitoring
prometheus-client==0.19.0
opentelemetry-api==1.22.0
```

---

## Project Structure

```
quant_trading_framework/
├── src/
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── base_agent.py
│   │   ├── supervisor.py
│   │   ├── perception/
│   │   │   ├── market_data_agent.py
│   │   │   ├── news_sentiment_agent.py
│   │   │   └── social_media_agent.py
│   │   ├── analysis/
│   │   │   ├── fundamental_analyst.py
│   │   │   ├── technical_analyst.py
│   │   │   └── quant_analyst.py
│   │   ├── research/
│   │   │   ├── bullish_researcher.py
│   │   │   ├── bearish_researcher.py
│   │   │   └── debate_system.py
│   │   └── execution/
│   │       ├── trader_agent.py
│   │       ├── risk_manager.py
│   │       └── portfolio_manager.py
│   │
│   ├── intelligence/
│   │   ├── llm_brain.py
│   │   ├── financial_cot.py
│   │   ├── smart_scheduler.py
│   │   └── rl/
│   │       ├── environments.py
│   │       ├── agents.py
│   │       └── training.py
│   │
│   ├── data/
│   │   ├── data_manager.py
│   │   ├── processors.py
│   │   └── sources/
│   │       ├── yfinance_api.py
│   │       ├── alpaca_api.py
│   │       └── alpha_vantage_api.py
│   │
│   ├── backtesting/
│   │   ├── engine.py
│   │   ├── metrics.py
│   │   └── visualization.py
│   │
│   ├── trading/
│   │   ├── live_engine.py
│   │   ├── broker_interface.py
│   │   └── order_manager.py
│   │
│   └── utils/
│       ├── config.py
│       ├── logging.py
│       └── monitoring.py
│
├── config/
│   ├── default.yaml
│   ├── development.yaml
│   └── production.yaml
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── backtests/
│
├── notebooks/
│   ├── 01_data_exploration.ipynb
│   ├── 02_agent_testing.ipynb
│   └── 03_strategy_development.ipynb
│
├── scripts/
│   ├── train_rl_agent.py
│   ├── backtest_strategy.py
│   └── deploy_to_production.py
│
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── README.md
```

---

## Core Implementation

### 1. Base Agent Class

**src/agents/base_agent.py**:
```python
from abc import ABC, abstractmethod
from typing import Any, Dict, List
from dataclasses import dataclass
from loguru import logger

@dataclass
class AgentConfig:
    """Agent configuration"""
    name: str
    role: str
    llm_model: str = "gpt-4o-mini"
    temperature: float = 0.0
    max_tokens: int = 4000
    tools: List[str] = None

class BaseAgent(ABC):
    """Base class for all agents"""
    
    def __init__(self, config: AgentConfig):
        self.config = config
        self.name = config.name
        self.role = config.role
        self.llm = self._initialize_llm()
        self.tools = self._initialize_tools()
        self.memory = []
        
        logger.info(f"Initialized {self.name} ({self.role})")
    
    def _initialize_llm(self):
        """Initialize LLM client"""
        from langchain_openai import ChatOpenAI
        
        return ChatOpenAI(
            model=self.config.llm_model,
            temperature=self.config.temperature,
            max_tokens=self.config.max_tokens
        )
    
    @abstractmethod
    def _initialize_tools(self) -> List:
        """Initialize agent-specific tools"""
        pass
    
    @abstractmethod
    def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Execute agent task"""
        pass
    
    def log_execution(self, task: Dict, result: Dict):
        """Log execution for debugging and monitoring"""
        self.memory.append({
            'task': task,
            'result': result,
            'timestamp': datetime.now()
        })
        
        logger.debug(
            f"{self.name} executed task",
            task_type=task.get('type'),
            success=result.get('success', False)
        )
```

### 2. Supervisor Agent

**src/agents/supervisor.py**:
```python
from typing import List, Dict, Any
from langchain.agents import AgentExecutor
from langchain.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, END

class SupervisorAgent(BaseAgent):
    """Orchestrates multi-agent workflow"""
    
    def __init__(self, config: AgentConfig, agent_registry: 'AgentRegistry'):
        super().__init__(config)
        self.registry = agent_registry
        self.workflow = self._build_workflow()
    
    def _initialize_tools(self):
        """Supervisor doesn't need tools, delegates to other agents"""
        return []
    
    def _build_workflow(self):
        """Build LangGraph workflow"""
        workflow = StateGraph(dict)
        
        # Add nodes (agents)
        workflow.add_node("supervisor", self._supervisor_step)
        workflow.add_node("perception", self._perception_step)
        workflow.add_node("analysis", self._analysis_step)
        workflow.add_node("research", self._research_step)
        workflow.add_node("execution", self._execution_step)
        
        # Add edges (flow)
        workflow.set_entry_point("supervisor")
        workflow.add_edge("supervisor", "perception")
        workflow.add_edge("perception", "analysis")
        workflow.add_edge("analysis", "research")
        workflow.add_edge("research", "execution")
        workflow.add_edge("execution", END)
        
        return workflow.compile()
    
    def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Execute multi-agent workflow"""
        logger.info(f"Supervisor received task: {task.get('objective')}")
        
        initial_state = {
            'objective': task.get('objective'),
            'ticker': task.get('ticker'),
            'context': {},
            'decisions': []
        }
        
        # Run workflow
        final_state = self.workflow.invoke(initial_state)
        
        return {
            'success': True,
            'decision': final_state['decisions'][-1],
            'context': final_state['context']
        }
    
    def _supervisor_step(self, state: Dict) -> Dict:
        """Decompose task and plan execution"""
        prompt = ChatPromptTemplate.from_template("""
        You are a trading firm supervisor. Break down this objective:
        
        Objective: {objective}
        Ticker: {ticker}
        
        Create an execution plan with these steps:
        1. Perception: What data do we need?
        2. Analysis: What analysis should we perform?
        3. Research: What research questions to explore?
        4. Execution: What trading decision to make?
        
        Provide a structured plan.
        """)
        
        response = self.llm.invoke(
            prompt.format_messages(
                objective=state['objective'],
                ticker=state['ticker']
            )
        )
        
        state['context']['plan'] = response.content
        return state
    
    def _perception_step(self, state: Dict) -> Dict:
        """Gather market data"""
        perception_agents = self.registry.get_agents_by_role('perception')
        
        results = []
        for agent in perception_agents:
            result = agent.execute({
                'ticker': state['ticker'],
                'task': 'gather_data'
            })
            results.append(result)
        
        state['context']['market_data'] = self._aggregate_results(results)
        return state
    
    def _analysis_step(self, state: Dict) -> Dict:
        """Perform financial analysis"""
        analysis_agents = self.registry.get_agents_by_role('analysis')
        
        results = []
        for agent in analysis_agents:
            result = agent.execute({
                'ticker': state['ticker'],
                'data': state['context']['market_data'],
                'task': 'analyze'
            })
            results.append(result)
        
        state['context']['analysis'] = self._aggregate_results(results)
        return state
    
    def _research_step(self, state: Dict) -> Dict:
        """Conduct research and debate"""
        from src.agents.research.debate_system import DebateSystem
        
        debate = DebateSystem(max_rounds=3)
        decision = debate.conduct_debate(
            state['ticker'],
            state['context']
        )
        
        state['context']['research'] = decision
        return state
    
    def _execution_step(self, state: Dict) -> Dict:
        """Make final trading decision"""
        execution_agents = self.registry.get_agents_by_role('execution')
        
        # Get trader recommendation
        trader = self.registry.get_agent('trader')
        trade_rec = trader.execute({
            'ticker': state['ticker'],
            'context': state['context'],
            'task': 'generate_signal'
        })
        
        # Risk management approval
        risk_mgr = self.registry.get_agent('risk_manager')
        risk_approval = risk_mgr.execute({
            'recommendation': trade_rec,
            'task': 'approve_trade'
        })
        
        # Portfolio manager final decision
        port_mgr = self.registry.get_agent('portfolio_manager')
        final_decision = port_mgr.execute({
            'recommendation': trade_rec,
            'risk_approval': risk_approval,
            'task': 'make_decision'
        })
        
        state['decisions'].append(final_decision)
        return state
    
    def _aggregate_results(self, results: List[Dict]) -> Dict:
        """Aggregate results from multiple agents"""
        return {
            'agents': [r['agent'] for r in results],
            'outputs': [r['output'] for r in results],
            'timestamp': datetime.now()
        }
```

### 3. Technical Analyst Agent

**src/agents/analysis/technical_analyst.py**:
```python
import pandas as pd
import pandas_ta as ta
from typing import Dict, Any

class TechnicalAnalyst(BaseAgent):
    """Analyzes technical indicators"""
    
    def _initialize_tools(self):
        """Technical analysis tools"""
        return ['ta_library', 'chart_patterns']
    
    def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Perform technical analysis"""
        ticker = task['ticker']
        data = task['data']
        
        # Calculate indicators
        indicators = self._calculate_indicators(data)
        
        # Detect patterns
        patterns = self._detect_patterns(data)
        
        # Generate signals
        signals = self._generate_signals(indicators, patterns)
        
        # LLM interpretation
        interpretation = self._interpret_signals(ticker, signals)
        
        return {
            'agent': self.name,
            'success': True,
            'output': {
                'indicators': indicators,
                'patterns': patterns,
                'signals': signals,
                'interpretation': interpretation
            }
        }
    
    def _calculate_indicators(self, df: pd.DataFrame) -> Dict:
        """Calculate technical indicators"""
        df_ta = df.copy()
        
        # Trend indicators
        df_ta['SMA_20'] = ta.sma(df_ta['close'], length=20)
        df_ta['SMA_50'] = ta.sma(df_ta['close'], length=50)
        df_ta['EMA_12'] = ta.ema(df_ta['close'], length=12)
        df_ta['EMA_26'] = ta.ema(df_ta['close'], length=26)
        
        # Momentum indicators
        df_ta['RSI'] = ta.rsi(df_ta['close'], length=14)
        macd = ta.macd(df_ta['close'])
        df_ta['MACD'] = macd['MACD_12_26_9']
        df_ta['MACD_signal'] = macd['MACDs_12_26_9']
        
        # Volatility indicators
        bbands = ta.bbands(df_ta['close'], length=20)
        df_ta['BB_upper'] = bbands['BBU_20_2.0']
        df_ta['BB_middle'] = bbands['BBM_20_2.0']
        df_ta['BB_lower'] = bbands['BBL_20_2.0']
        df_ta['ATR'] = ta.atr(df_ta['high'], df_ta['low'], df_ta['close'])
        
        # Volume indicators
        df_ta['OBV'] = ta.obv(df_ta['close'], df_ta['volume'])
        df_ta['VWAP'] = ta.vwap(df_ta['high'], df_ta['low'], df_ta['close'], df_ta['volume'])
        
        # Return latest values
        latest = df_ta.iloc[-1]
        return {
            'trend': {
                'SMA_20': latest['SMA_20'],
                'SMA_50': latest['SMA_50'],
                'price_vs_SMA20': (latest['close'] / latest['SMA_20'] - 1) * 100,
                'golden_cross': latest['SMA_20'] > latest['SMA_50']
            },
            'momentum': {
                'RSI': latest['RSI'],
                'MACD': latest['MACD'],
                'MACD_signal': latest['MACD_signal'],
                'MACD_bullish': latest['MACD'] > latest['MACD_signal']
            },
            'volatility': {
                'ATR': latest['ATR'],
                'BB_width': (latest['BB_upper'] - latest['BB_lower']) / latest['BB_middle'],
                'price_position': 'upper' if latest['close'] > latest['BB_upper'] 
                                  else 'lower' if latest['close'] < latest['BB_lower']
                                  else 'middle'
            },
            'volume': {
                'OBV': latest['OBV'],
                'VWAP': latest['VWAP'],
                'price_vs_VWAP': (latest['close'] / latest['VWAP'] - 1) * 100
            }
        }
    
    def _detect_patterns(self, df: pd.DataFrame) -> Dict:
        """Detect chart patterns"""
        patterns = {}
        
        # Support/Resistance
        highs = df['high'].rolling(window=20).max()
        lows = df['low'].rolling(window=20).min()
        
        patterns['support'] = lows.iloc[-1]
        patterns['resistance'] = highs.iloc[-1]
        
        # Trend
        sma_50 = df['close'].rolling(50).mean()
        patterns['trend'] = 'uptrend' if df['close'].iloc[-1] > sma_50.iloc[-1] else 'downtrend'
        
        # Candlestick patterns (simplified)
        last_candle = df.iloc[-1]
        body = abs(last_candle['close'] - last_candle['open'])
        total_range = last_candle['high'] - last_candle['low']
        
        if body / total_range < 0.3:
            patterns['candle_pattern'] = 'doji'
        elif last_candle['close'] > last_candle['open']:
            patterns['candle_pattern'] = 'bullish'
        else:
            patterns['candle_pattern'] = 'bearish'
        
        return patterns
    
    def _generate_signals(self, indicators: Dict, patterns: Dict) -> Dict:
        """Generate trading signals"""
        signals = {
            'trend_signal': 0,  # -1 (bearish), 0 (neutral), 1 (bullish)
            'momentum_signal': 0,
            'volatility_signal': 0,
            'volume_signal': 0
        }
        
        # Trend signal
        if indicators['trend']['golden_cross']:
            signals['trend_signal'] += 1
        if indicators['trend']['price_vs_SMA20'] > 5:
            signals['trend_signal'] += 1
        elif indicators['trend']['price_vs_SMA20'] < -5:
            signals['trend_signal'] -= 1
        
        # Momentum signal
        if indicators['momentum']['RSI'] < 30:
            signals['momentum_signal'] = 1  # Oversold, bullish
        elif indicators['momentum']['RSI'] > 70:
            signals['momentum_signal'] = -1  # Overbought, bearish
        
        if indicators['momentum']['MACD_bullish']:
            signals['momentum_signal'] += 1
        
        # Overall signal
        signals['overall'] = sum([
            signals['trend_signal'],
            signals['momentum_signal'],
            signals['volume_signal']
        ]) / 3
        
        return signals
    
    def _interpret_signals(self, ticker: str, signals: Dict) -> str:
        """Use LLM to interpret signals"""
        prompt = f"""
        You are a senior technical analyst. Interpret these signals for {ticker}:
        
        Signals: {signals}
        
        Provide a concise analysis (2-3 sentences):
        1. What is the current technical setup?
        2. What is your recommendation (buy/sell/hold)?
        3. What are key price levels to watch?
        """
        
        response = self.llm.invoke(prompt)
        return response.content
```

### 4. Fundamental Analyst with Financial CoT

**src/agents/analysis/fundamental_analyst.py**:
```python
from src.intelligence.financial_cot import FinancialCoT

class FundamentalAnalyst(BaseAgent):
    """Analyzes company fundamentals"""
    
    def __init__(self, config: AgentConfig):
        super().__init__(config)
        self.cot = FinancialCoT(self.llm)
    
    def _initialize_tools(self):
        return ['sec_edgar', 'financial_ratios', 'dcf_model']
    
    def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Perform fundamental analysis using CoT"""
        ticker = task['ticker']
        
        # Step 1: Gather Financial Data
        financials = self._gather_financials(ticker)
        
        # Step 2: Calculate Ratios
        ratios = self._calculate_ratios(financials)
        
        # Step 3: DCF Valuation
        intrinsic_value = self._dcf_valuation(ticker, financials)
        
        # Step 4: Chain-of-Thought Analysis
        analysis = self.cot.analyze_fundamentals(
            ticker=ticker,
            financials=financials,
            ratios=ratios,
            intrinsic_value=intrinsic_value
        )
        
        return {
            'agent': self.name,
            'success': True,
            'output': {
                'ratios': ratios,
                'intrinsic_value': intrinsic_value,
                'analysis': analysis
            }
        }
    
    def _gather_financials(self, ticker: str) -> Dict:
        """Gather financial statements"""
        import yfinance as yf
        
        stock = yf.Ticker(ticker)
        
        return {
            'income_statement': stock.income_stmt,
            'balance_sheet': stock.balance_sheet,
            'cash_flow': stock.cashflow,
            'info': stock.info
        }
    
    def _calculate_ratios(self, financials: Dict) -> Dict:
        """Calculate key financial ratios"""
        info = financials['info']
        
        ratios = {
            'profitability': {
                'ROE': info.get('returnOnEquity', 0) * 100,
                'ROA': info.get('returnOnAssets', 0) * 100,
                'profit_margin': info.get('profitMargins', 0) * 100,
                'operating_margin': info.get('operatingMargins', 0) * 100
            },
            'liquidity': {
                'current_ratio': info.get('currentRatio', 0),
                'quick_ratio': info.get('quickRatio', 0),
            },
            'solvency': {
                'debt_to_equity': info.get('debtToEquity', 0),
                'interest_coverage': info.get('interestCoverage', 0)
            },
            'valuation': {
                'PE_ratio': info.get('trailingPE', 0),
                'PB_ratio': info.get('priceToBook', 0),
                'PS_ratio': info.get('priceToSalesTrailing12Months', 0),
                'PEG_ratio': info.get('pegRatio', 0)
            }
        }
        
        return ratios
    
    def _dcf_valuation(self, ticker: str, financials: Dict) -> float:
        """Discounted Cash Flow valuation"""
        # Simplified DCF
        fcf = financials['cash_flow'].loc['Free Cash Flow'].iloc[0]
        growth_rate = 0.05  # 5% perpetual growth
        discount_rate = 0.10  # 10% WACC
        
        # Project 5 years of cash flows
        projected_fcf = []
        for year in range(1, 6):
            fcf *= (1 + growth_rate)
            pv_fcf = fcf / ((1 + discount_rate) ** year)
            projected_fcf.append(pv_fcf)
        
        # Terminal value
        terminal_fcf = projected_fcf[-1] * (1 + growth_rate)
        terminal_value = terminal_fcf / (discount_rate - growth_rate)
        pv_terminal = terminal_value / ((1 + discount_rate) ** 5)
        
        # Enterprise value
        enterprise_value = sum(projected_fcf) + pv_terminal
        
        # Equity value
        info = financials['info']
        net_debt = info.get('totalDebt', 0) - info.get('totalCash', 0)
        equity_value = enterprise_value - net_debt
        
        # Per share value
        shares_outstanding = info.get('sharesOutstanding', 1)
        intrinsic_value_per_share = equity_value / shares_outstanding
        
        return intrinsic_value_per_share
```

### 5. RL Trader Agent

**src/agents/execution/trader_agent.py**:
```python
from stable_baselines3 import PPO, SAC
import numpy as np

class TraderAgent(BaseAgent):
    """RL-based trading agent"""
    
    def __init__(self, config: AgentConfig):
        super().__init__(config)
        self.rl_model = self._load_model()
    
    def _initialize_tools(self):
        return ['rl_model', 'portfolio_optimizer']
    
    def _load_model(self):
        """Load pre-trained RL model"""
        try:
            model = PPO.load("models/ppo_trader_v1")
            logger.info("Loaded pre-trained RL model")
            return model
        except:
            logger.warning("No pre-trained model found. Using random policy.")
            return None
    
    def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Generate trading signal"""
        ticker = task['ticker']
        context = task['context']
        
        # Prepare state for RL agent
        state = self._prepare_state(context)
        
        # Get action from RL model
        if self.rl_model:
            action, _states = self.rl_model.predict(state, deterministic=True)
        else:
            action = self._fallback_strategy(context)
        
        # Interpret action
        recommendation = self._interpret_action(action, ticker, context)
        
        return {
            'agent': self.name,
            'success': True,
            'output': recommendation
        }
    
    def _prepare_state(self, context: Dict) -> np.ndarray:
        """Convert context to RL state vector"""
        market_data = context.get('market_data', {})
        analysis = context.get('analysis', {})
        
        # Extract features
        features = []
        
        # Price features
        features.append(market_data.get('close', 0))
        features.append(market_data.get('volume', 0))
        
        # Technical indicators
        tech_analysis = analysis.get('technical', {})
        features.append(tech_analysis.get('RSI', 50))
        features.append(tech_analysis.get('MACD', 0))
        
        # Fundamental features
        fund_analysis = analysis.get('fundamental', {})
        features.append(fund_analysis.get('PE_ratio', 15))
        features.append(fund_analysis.get('ROE', 0))
        
        return np.array(features, dtype=np.float32)
    
    def _fallback_strategy(self, context: Dict) -> float:
        """Simple fallback strategy if no RL model"""
        tech = context.get('analysis', {}).get('technical', {})
        fund = context.get('analysis', {}).get('fundamental', {})
        
        # Combine technical and fundamental signals
        tech_signal = tech.get('overall_signal', 0)
        
        # Fundamental signal (simplified)
        pe_ratio = fund.get('PE_ratio', 15)
        fund_signal = 1 if pe_ratio < 20 else -1 if pe_ratio > 30 else 0
        
        # Average signals
        signal = (tech_signal + fund_signal) / 2
        
        return signal
    
    def _interpret_action(self, action: float, ticker: str, context: Dict) -> Dict:
        """Convert RL action to trading recommendation"""
        current_price = context.get('market_data', {}).get('close', 0)
        
        # Action is typically in range [-1, 1]
        # -1: strong sell, 0: hold, 1: strong buy
        
        if action > 0.3:
            decision = 'BUY'
            size = min(action, 1.0)  # Position size as % of portfolio
            stop_loss = current_price * 0.95  # 5% below
            take_profit = current_price * 1.10  # 10% above
        elif action < -0.3:
            decision = 'SELL'
            size = min(abs(action), 1.0)
            stop_loss = None
            take_profit = None
        else:
            decision = 'HOLD'
            size = 0
            stop_loss = None
            take_profit = None
        
        return {
            'ticker': ticker,
            'decision': decision,
            'size': size,
            'entry_price': current_price,
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'confidence': abs(action),
            'timestamp': datetime.now()
        }
```

### 6. Financial Chain-of-Thought

**src/intelligence/financial_cot.py**:
```python
from langchain.prompts import ChatPromptTemplate

class FinancialCoT:
    """Financial Chain-of-Thought reasoning"""
    
    def __init__(self, llm):
        self.llm = llm
    
    def analyze_fundamentals(
        self, 
        ticker: str, 
        financials: Dict, 
        ratios: Dict, 
        intrinsic_value: float
    ) -> str:
        """Structured fundamental analysis"""
        
        prompt = ChatPromptTemplate.from_template("""
        You are a senior equity analyst. Analyze {ticker} step-by-step:
        
        STEP 1: FINANCIAL HEALTH ASSESSMENT
        Profitability Ratios:
        - ROE: {roe}%
        - ROA: {roa}%
        - Profit Margin: {profit_margin}%
        
        Question: Is the company profitable and efficient?
        Analysis: [Your reasoning]
        
        STEP 2: SOLVENCY & LIQUIDITY
        - Current Ratio: {current_ratio}
        - Debt/Equity: {debt_to_equity}
        
        Question: Can the company meet its obligations?
        Analysis: [Your reasoning]
        
        STEP 3: VALUATION
        - P/E Ratio: {pe_ratio}
        - Current Price: ${current_price}
        - Intrinsic Value (DCF): ${intrinsic_value}
        - Upside/Downside: {upside}%
        
        Question: Is the stock overvalued or undervalued?
        Analysis: [Your reasoning]
        
        STEP 4: GROWTH PROSPECTS
        - Revenue Growth: {revenue_growth}%
        - EPS Growth: {eps_growth}%
        
        Question: What is the growth trajectory?
        Analysis: [Your reasoning]
        
        STEP 5: RISKS
        Question: What are the top 3 risks?
        1. [Risk 1]
        2. [Risk 2]
        3. [Risk 3]
        
        STEP 6: FINAL RECOMMENDATION
        Based on the above analysis:
        - Investment Thesis: [2-3 sentences]
        - Recommendation: [BUY/HOLD/SELL]
        - Price Target: $[target]
        - Time Horizon: [weeks/months]
        - Confidence Level: [0-100]%
        
        Think step-by-step and show your reasoning at each step.
        """)
        
        # Extract values
        info = financials.get('info', {})
        current_price = info.get('currentPrice', 0)
        upside = ((intrinsic_value - current_price) / current_price) * 100
        
        # Format prompt
        messages = prompt.format_messages(
            ticker=ticker,
            roe=ratios['profitability']['ROE'],
            roa=ratios['profitability']['ROA'],
            profit_margin=ratios['profitability']['profit_margin'],
            current_ratio=ratios['liquidity']['current_ratio'],
            debt_to_equity=ratios['solvency']['debt_to_equity'],
            pe_ratio=ratios['valuation']['PE_ratio'],
            current_price=current_price,
            intrinsic_value=intrinsic_value,
            upside=upside,
            revenue_growth=info.get('revenueGrowth', 0) * 100,
            eps_growth=info.get('earningsGrowth', 0) * 100
        )
        
        # Get LLM response
        response = self.llm.invoke(messages)
        
        return response.content
```

### 7. Risk Manager

**src/agents/execution/risk_manager.py**:
```python
import numpy as np
from scipy import stats

class RiskManager(BaseAgent):
    """Manages trading risk"""
    
    def __init__(self, config: AgentConfig, limits: Dict):
        super().__init__(config)
        self.limits = limits
    
    def _initialize_tools(self):
        return ['var_calculator', 'position_sizer']
    
    def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Evaluate and approve/reject trade"""
        recommendation = task['recommendation']
        
        # Check all risk limits
        checks = {
            'position_size': self._check_position_size(recommendation),
            'sector_concentration': self._check_sector_concentration(recommendation),
            'var_limit': self._check_var(recommendation),
            'correlation': self._check_correlation(recommendation),
            'volatility': self._check_volatility(recommendation)
        }
        
        # Approve if all checks pass
        approved = all(checks.values())
        
        if not approved:
            # Log which checks failed
            failed_checks = [k for k, v in checks.items() if not v]
            logger.warning(f"Trade rejected. Failed checks: {failed_checks}")
        
        return {
            'agent': self.name,
            'success': True,
            'output': {
                'approved': approved,
                'checks': checks,
                'modified_size': self._calculate_safe_size(recommendation) if not approved else None
            }
        }
    
    def _check_position_size(self, rec: Dict) -> bool:
        """Ensure position doesn't exceed limit"""
        max_position_pct = self.limits.get('max_position_size', 0.10)
        position_size = rec.get('size', 0)
        
        return position_size <= max_position_pct
    
    def _check_sector_concentration(self, rec: Dict) -> bool:
        """Check sector exposure"""
        # Would need portfolio context
        # Simplified: always pass
        return True
    
    def _check_var(self, rec: Dict) -> bool:
        """Value at Risk check"""
        # Calculate portfolio VaR
        returns = self._get_portfolio_returns()
        var_95 = np.percentile(returns, 5)
        
        max_var = self.limits.get('max_var', -0.05)  # -5%
        
        return var_95 > max_var
    
    def _check_correlation(self, rec: Dict) -> bool:
        """Check correlation with existing positions"""
        # Simplified: always pass
        return True
    
    def _check_volatility(self, rec: Dict) -> bool:
        """Check if volatility is acceptable"""
        ticker = rec.get('ticker')
        
        # Get historical volatility
        import yfinance as yf
        stock = yf.Ticker(ticker)
        hist = stock.history(period='3mo')
        returns = hist['Close'].pct_change().dropna()
        volatility = returns.std() * np.sqrt(252)  # Annualized
        
        max_volatility = self.limits.get('max_volatility', 0.50)  # 50%
        
        return volatility <= max_volatility
    
    def _get_portfolio_returns(self) -> np.ndarray:
        """Get historical portfolio returns"""
        # Mock data for demonstration
        return np.random.normal(0.001, 0.02, 252)  # 1 year of returns
    
    def _calculate_safe_size(self, rec: Dict) -> float:
        """Calculate maximum safe position size"""
        # Kelly Criterion
        win_rate = 0.55  # 55% win rate
        avg_win = 0.10  # 10% avg win
        avg_loss = 0.05  # 5% avg loss
        
        kelly_pct = (win_rate * avg_win - (1 - win_rate) * avg_loss) / avg_win
        
        # Use fraction of Kelly (25% for safety)
        safe_size = kelly_pct * 0.25
        
        return min(safe_size, self.limits.get('max_position_size', 0.10))
```

---

## Next Steps

1. **Set up development environment**
2. **Implement data pipeline**
3. **Build and test individual agents**
4. **Train RL agents**
5. **Run backtests**
6. **Deploy to paper trading**
7. **Monitor and iterate**

For complete implementation details, see the full codebase in the repository.
