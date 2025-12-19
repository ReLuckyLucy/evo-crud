from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import create_engine, Column, Integer, String, DateTime, JSON, ForeignKey, text
from sqlalchemy.orm import sessionmaker, relationship, declarative_base, Session
from datetime import datetime
import pandas as pd
import io
import json
import traceback

# --- 1. 数据库配置 ---
# 确保 Docker 容器已经启动，并且端口映射为 3306
DATABASE_URL = "mysql+pymysql://root:root@localhost:3306/evo_db"

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- 2. 模型定义 ---
class Dataset(Base):
    __tablename__ = "datasets"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255))
    created_at = Column(DateTime, default=datetime.now)

class Record(Base):
    __tablename__ = "records"
    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"))
    data = Column(JSON) # 核心：存储任意Excel行数据

# 自动创建表结构
Base.metadata.create_all(bind=engine)

# --- 3. App 初始化 ---
app = FastAPI()

# 配置 CORS (允许前端跨域访问)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 依赖注入：获取数据库会话
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# --- 4. API 接口 ---

# (1) 导入 Excel (包含终极清洗修复)
@app.post("/upload/")
async def upload_excel(file: UploadFile = File(...), db: Session = Depends(get_db)):
    print(f"📥 正在接收文件: {file.filename} ...")
    try:
        # 读取文件二进制内容
        contents = await file.read()
        
        # A. 尝试读取 Excel
        df = None
        try:
            # 优先尝试默认引擎 (处理 .xlsx)
            df = pd.read_excel(io.BytesIO(contents))
        except Exception:
            # 如果失败，尝试 xlrd 引擎 (处理旧版 .xls)
            try:
                print("⚠️ 默认读取失败，尝试使用 xlrd 引擎...")
                df = pd.read_excel(io.BytesIO(contents), engine='xlrd')
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"无法解析 Excel 文件，请确认格式。错误: {str(e)}")

        if df is None:
            raise HTTPException(status_code=400, detail="文件内容为空或无法识别")

        # B. 数据清洗 (解决 Timestamp 报错的核心步骤)
        # 将 DataFrame 转换为 JSON 字符串，强制将时间格式转为 ISO 字符串
        # orient='records' 会生成 [{'col': val}, ...] 的结构
        json_str = df.to_json(orient='records', date_format='iso')
        
        # 再解析回 Python 对象 (List[Dict])
        records_data = json.loads(json_str)

        # C. 写入数据库
        # 1. 创建数据集记录
        dataset = Dataset(name=file.filename)
        db.add(dataset)
        db.commit()
        db.refresh(dataset)
        
        # 2. 批量创建行记录
        db_records = []
        for row in records_data:
            # row 此时已经是纯净的 dict，里面全是字符串/数字/布尔值，没有 Timestamp
            db_records.append(Record(dataset_id=dataset.id, data=row))
        
        db.add_all(db_records)
        db.commit()
        
        print(f"✅ 成功导入 {len(db_records)} 条数据")
        return {"message": "导入成功", "dataset_id": dataset.id, "rows": len(db_records)}

    except Exception as e:
        # 发生错误时回滚，防止数据库死锁
        db.rollback()
        print("❌ 上传失败，错误堆栈如下:")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"服务器内部错误: {str(e)}")

# (2) 获取所有表格列表
@app.get("/datasets/")
def get_datasets(db: Session = Depends(get_db)):
    return db.query(Dataset).order_by(Dataset.created_at.desc()).all()

# (3) 搜索与查询
@app.get("/search/")
def search_data(
    q: str = Query("", description="搜索关键词"),
    dataset_id: int = Query(None, description="指定表格ID"),
    db: Session = Depends(get_db)
):
    # 联表查询：查数据的同时，把表名也带上
    query = db.query(Record, Dataset.name.label("table_name"))\
              .join(Dataset, Record.dataset_id == Dataset.id)
    
    # 范围筛选
    if dataset_id and dataset_id != -1: # -1 代表全表搜索
        query = query.filter(Record.dataset_id == dataset_id)
    
    # 关键词搜索
    if q:
        # MySQL JSON 字段转字符串后进行模糊匹配
        query = query.filter(text("CAST(records.data AS CHAR) LIKE :q")).params(q=f"%{q}%")
    
    # 限制返回数量，防止前端卡死
    results = query.limit(200).all()
    
    # 格式化返回数据
    formatted = []
    for row in results:
        item = row.Record.data # 这里是 JSON 字典
        item['_id'] = row.Record.id
        item['_table'] = row.table_name # 注入表名
        formatted.append(item)
        
    return formatted

# (4) 导出为 Excel
@app.get("/export/{dataset_id}")
def export_excel(dataset_id: int, db: Session = Depends(get_db)):
    records = db.query(Record).filter(Record.dataset_id == dataset_id).all()
    if not records:
        raise HTTPException(404, "该表格无数据")
    
    # 提取 JSON 数据转为 DataFrame
    data_list = [r.data for r in records]
    df = pd.DataFrame(data_list)
    
    # 写入内存流
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False)
    output.seek(0)
    
    # 设置响应头，让浏览器下载
    headers = {"Content-Disposition": f"attachment; filename=export_{dataset_id}.xlsx"}
    return StreamingResponse(
        output, 
        headers=headers, 
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

# (5) 删除表格
@app.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: int, db: Session = Depends(get_db)):
    try:
        # 先删数据行
        db.query(Record).filter(Record.dataset_id == dataset_id).delete()
        # 再删表记录
        db.query(Dataset).filter(Dataset.id == dataset_id).delete()
        db.commit()
        return {"message": "删除成功"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))