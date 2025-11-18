"""
AWS Glue ETL Job: CSV to Parquet Converter
Uses DynamicFrames for efficient data transformation
"""

import sys
import boto3
from urllib.parse import urlparse
from awsglue.transforms import *
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext
from awsglue.context import GlueContext
from awsglue.job import Job
from awsglue.dynamicframe import DynamicFrame
from pyspark.sql.functions import current_timestamp, lit

# Initialize Glue context
sc = SparkContext()
glueContext = GlueContext(sc)
spark = glueContext.spark_session
job = Job(glueContext)

# Get job parameters
args = getResolvedOptions(sys.argv, ["JOB_NAME", "input_path", "output_path"])
job.init(args["JOB_NAME"], args)

# Set log level
sc.setLogLevel("WARN")

# Log job parameters
input_path = args["input_path"]
output_path = args["output_path"]

print("=" * 80)
print("AWS Glue ETL Job: CSV to Parquet Conversion")
print("=" * 80)
print(f"Job Name: {args['JOB_NAME']}")
print(f"Input Path: {input_path}")
print(f"Output Path: {output_path}")
print("=" * 80)


def clean_s3_path(s3_path):
    
    parsed_url = urlparse(s3_path)
    bucket_name = parsed_url.netloc
    prefix = parsed_url.path.lstrip('/')
    s3 = boto3.resource('s3')
    bucket = s3.Bucket(bucket_name)
    objects = bucket.objects.filter(Prefix=prefix)
    deleted = objects.delete()

# Clean destination path in S3
clean_s3_path(output_path)

# Read CSV data
datasource = glueContext.create_dynamic_frame.from_options(
    connection_type="s3",
    connection_options={
        "paths": [input_path],
        "recurse": True
    },
    format="csv",
    format_options={
        "withHeader": True,
        "separator": ",",
        "optimizePerformance": True,
        "quoteChar": '"',
        "escapeChar": "\\",
    },
    transformation_ctx="datasource"
)

# Validate data was loaded
record_count = datasource.count()
print(f"✓ Successfully loaded {record_count} records")

if record_count == 0:
    raise Exception("No data found in input path. Please check the CSV file location.")

# Clean column names (remove whitespace and special characters)
# Convert to DataFrame to rename columns
df = datasource.toDF()

# Clean column names: strip whitespace, replace spaces with underscores
cleaned_columns = []
for col_name in df.columns:
    clean_name = col_name.strip()
    clean_name = clean_name.replace(' ', '_')
    clean_name = ''.join(c if c.isalnum() or c == '_' else '_' for c in clean_name)
    if clean_name and clean_name[0].isdigit():
        clean_name = '_' + clean_name
    cleaned_columns.append(clean_name)

print(f"Column name mapping:")
for old, new in zip(df.columns, cleaned_columns):
    if old != new:
        print(f"  '{old}' -> '{new}'")

# Rename columns
df_renamed = df.toDF(*cleaned_columns)

# Convert back to DynamicFrame
datasource = DynamicFrame.fromDF(df_renamed, glueContext, "datasource_cleaned")

# Resolve choice types (handle ambiguous types)
# This converts choice types to a definitive type
resolved_frame = ResolveChoice.apply(
    frame=datasource,
    choice="make_struct",
    transformation_ctx="resolved_frame"
)

# Write the DynamicFrame to S3 in Parquet format
glueContext.write_dynamic_frame.from_options(
    frame=resolved_frame,
    connection_type="s3",
    connection_options={
        "path": output_path,
        "partitionKeys": [] 
    },
    format="parquet",
    format_options={
        "compression": "snappy"
    },
    transformation_ctx="parquet_sink"
)

final_record_count = resolved_frame.count()
print(f"✓ Successfully wrote {final_record_count} records to {output_path}")

# Commit the job
job.commit() 