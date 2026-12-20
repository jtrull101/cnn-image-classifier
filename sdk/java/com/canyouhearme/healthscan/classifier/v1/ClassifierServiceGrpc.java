package com.canyouhearme.healthscan.classifier.v1;

import static io.grpc.MethodDescriptor.generateFullMethodName;

/**
 * <pre>
 * All calls require mTLS, a Keycloak bearer token and a finite deadline.
 * </pre>
 */
@io.grpc.stub.annotations.GrpcGenerated
public final class ClassifierServiceGrpc {

  private ClassifierServiceGrpc() {}

  public static final java.lang.String SERVICE_NAME = "classifier.v1.ClassifierService";

  // Static method descriptors that strictly reflect the proto.
  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetHealthRequest,
      com.canyouhearme.healthscan.classifier.v1.GetHealthResponse> getGetHealthMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "GetHealth",
      requestType = com.canyouhearme.healthscan.classifier.v1.GetHealthRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.GetHealthResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetHealthRequest,
      com.canyouhearme.healthscan.classifier.v1.GetHealthResponse> getGetHealthMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetHealthRequest, com.canyouhearme.healthscan.classifier.v1.GetHealthResponse> getGetHealthMethod;
    if ((getGetHealthMethod = ClassifierServiceGrpc.getGetHealthMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getGetHealthMethod = ClassifierServiceGrpc.getGetHealthMethod) == null) {
          ClassifierServiceGrpc.getGetHealthMethod = getGetHealthMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.GetHealthRequest, com.canyouhearme.healthscan.classifier.v1.GetHealthResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "GetHealth"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.GetHealthRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.GetHealthResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("GetHealth"))
              .build();
        }
      }
    }
    return getGetHealthMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListModelsRequest,
      com.canyouhearme.healthscan.classifier.v1.ListModelsResponse> getListModelsMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "ListModels",
      requestType = com.canyouhearme.healthscan.classifier.v1.ListModelsRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.ListModelsResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListModelsRequest,
      com.canyouhearme.healthscan.classifier.v1.ListModelsResponse> getListModelsMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListModelsRequest, com.canyouhearme.healthscan.classifier.v1.ListModelsResponse> getListModelsMethod;
    if ((getListModelsMethod = ClassifierServiceGrpc.getListModelsMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getListModelsMethod = ClassifierServiceGrpc.getListModelsMethod) == null) {
          ClassifierServiceGrpc.getListModelsMethod = getListModelsMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.ListModelsRequest, com.canyouhearme.healthscan.classifier.v1.ListModelsResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "ListModels"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ListModelsRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ListModelsResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("ListModels"))
              .build();
        }
      }
    }
    return getListModelsMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest,
      com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse> getDiscoverModelsMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "DiscoverModels",
      requestType = com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest,
      com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse> getDiscoverModelsMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest, com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse> getDiscoverModelsMethod;
    if ((getDiscoverModelsMethod = ClassifierServiceGrpc.getDiscoverModelsMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getDiscoverModelsMethod = ClassifierServiceGrpc.getDiscoverModelsMethod) == null) {
          ClassifierServiceGrpc.getDiscoverModelsMethod = getDiscoverModelsMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest, com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "DiscoverModels"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("DiscoverModels"))
              .build();
        }
      }
    }
    return getDiscoverModelsMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.LoadModelRequest,
      com.canyouhearme.healthscan.classifier.v1.LoadModelResponse> getLoadModelMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "LoadModel",
      requestType = com.canyouhearme.healthscan.classifier.v1.LoadModelRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.LoadModelResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.LoadModelRequest,
      com.canyouhearme.healthscan.classifier.v1.LoadModelResponse> getLoadModelMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.LoadModelRequest, com.canyouhearme.healthscan.classifier.v1.LoadModelResponse> getLoadModelMethod;
    if ((getLoadModelMethod = ClassifierServiceGrpc.getLoadModelMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getLoadModelMethod = ClassifierServiceGrpc.getLoadModelMethod) == null) {
          ClassifierServiceGrpc.getLoadModelMethod = getLoadModelMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.LoadModelRequest, com.canyouhearme.healthscan.classifier.v1.LoadModelResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "LoadModel"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.LoadModelRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.LoadModelResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("LoadModel"))
              .build();
        }
      }
    }
    return getLoadModelMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest,
      com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse> getActivateModelMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "ActivateModel",
      requestType = com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest,
      com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse> getActivateModelMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest, com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse> getActivateModelMethod;
    if ((getActivateModelMethod = ClassifierServiceGrpc.getActivateModelMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getActivateModelMethod = ClassifierServiceGrpc.getActivateModelMethod) == null) {
          ClassifierServiceGrpc.getActivateModelMethod = getActivateModelMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest, com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "ActivateModel"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("ActivateModel"))
              .build();
        }
      }
    }
    return getActivateModelMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest,
      com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse> getUnloadModelMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "UnloadModel",
      requestType = com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest,
      com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse> getUnloadModelMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest, com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse> getUnloadModelMethod;
    if ((getUnloadModelMethod = ClassifierServiceGrpc.getUnloadModelMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getUnloadModelMethod = ClassifierServiceGrpc.getUnloadModelMethod) == null) {
          ClassifierServiceGrpc.getUnloadModelMethod = getUnloadModelMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest, com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "UnloadModel"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("UnloadModel"))
              .build();
        }
      }
    }
    return getUnloadModelMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest,
      com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse> getListDatasetsMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "ListDatasets",
      requestType = com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest,
      com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse> getListDatasetsMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest, com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse> getListDatasetsMethod;
    if ((getListDatasetsMethod = ClassifierServiceGrpc.getListDatasetsMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getListDatasetsMethod = ClassifierServiceGrpc.getListDatasetsMethod) == null) {
          ClassifierServiceGrpc.getListDatasetsMethod = getListDatasetsMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest, com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "ListDatasets"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("ListDatasets"))
              .build();
        }
      }
    }
    return getListDatasetsMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest,
      com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse> getGetDatasetInfoMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "GetDatasetInfo",
      requestType = com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest,
      com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse> getGetDatasetInfoMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest, com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse> getGetDatasetInfoMethod;
    if ((getGetDatasetInfoMethod = ClassifierServiceGrpc.getGetDatasetInfoMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getGetDatasetInfoMethod = ClassifierServiceGrpc.getGetDatasetInfoMethod) == null) {
          ClassifierServiceGrpc.getGetDatasetInfoMethod = getGetDatasetInfoMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest, com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "GetDatasetInfo"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("GetDatasetInfo"))
              .build();
        }
      }
    }
    return getGetDatasetInfoMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest,
      com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse> getDeleteDatasetMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "DeleteDataset",
      requestType = com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest,
      com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse> getDeleteDatasetMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest, com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse> getDeleteDatasetMethod;
    if ((getDeleteDatasetMethod = ClassifierServiceGrpc.getDeleteDatasetMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getDeleteDatasetMethod = ClassifierServiceGrpc.getDeleteDatasetMethod) == null) {
          ClassifierServiceGrpc.getDeleteDatasetMethod = getDeleteDatasetMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest, com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "DeleteDataset"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("DeleteDataset"))
              .build();
        }
      }
    }
    return getDeleteDatasetMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest,
      com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse> getListTrainingJobsMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "ListTrainingJobs",
      requestType = com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest,
      com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse> getListTrainingJobsMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest, com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse> getListTrainingJobsMethod;
    if ((getListTrainingJobsMethod = ClassifierServiceGrpc.getListTrainingJobsMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getListTrainingJobsMethod = ClassifierServiceGrpc.getListTrainingJobsMethod) == null) {
          ClassifierServiceGrpc.getListTrainingJobsMethod = getListTrainingJobsMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest, com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "ListTrainingJobs"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("ListTrainingJobs"))
              .build();
        }
      }
    }
    return getListTrainingJobsMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.PredictRequest,
      com.canyouhearme.healthscan.classifier.v1.PredictResponse> getPredictMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "Predict",
      requestType = com.canyouhearme.healthscan.classifier.v1.PredictRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.PredictResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.PredictRequest,
      com.canyouhearme.healthscan.classifier.v1.PredictResponse> getPredictMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.PredictRequest, com.canyouhearme.healthscan.classifier.v1.PredictResponse> getPredictMethod;
    if ((getPredictMethod = ClassifierServiceGrpc.getPredictMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getPredictMethod = ClassifierServiceGrpc.getPredictMethod) == null) {
          ClassifierServiceGrpc.getPredictMethod = getPredictMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.PredictRequest, com.canyouhearme.healthscan.classifier.v1.PredictResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "Predict"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.PredictRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.PredictResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("Predict"))
              .build();
        }
      }
    }
    return getPredictMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest,
      com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse> getComparePredictionsMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "ComparePredictions",
      requestType = com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest,
      com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse> getComparePredictionsMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest, com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse> getComparePredictionsMethod;
    if ((getComparePredictionsMethod = ClassifierServiceGrpc.getComparePredictionsMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getComparePredictionsMethod = ClassifierServiceGrpc.getComparePredictionsMethod) == null) {
          ClassifierServiceGrpc.getComparePredictionsMethod = getComparePredictionsMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest, com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "ComparePredictions"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("ComparePredictions"))
              .build();
        }
      }
    }
    return getComparePredictionsMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest,
      com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse> getStartDownloadMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "StartDownload",
      requestType = com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest,
      com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse> getStartDownloadMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest, com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse> getStartDownloadMethod;
    if ((getStartDownloadMethod = ClassifierServiceGrpc.getStartDownloadMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getStartDownloadMethod = ClassifierServiceGrpc.getStartDownloadMethod) == null) {
          ClassifierServiceGrpc.getStartDownloadMethod = getStartDownloadMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest, com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "StartDownload"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("StartDownload"))
              .build();
        }
      }
    }
    return getStartDownloadMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest,
      com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse> getGetDownloadStatusMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "GetDownloadStatus",
      requestType = com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest,
      com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse> getGetDownloadStatusMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest, com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse> getGetDownloadStatusMethod;
    if ((getGetDownloadStatusMethod = ClassifierServiceGrpc.getGetDownloadStatusMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getGetDownloadStatusMethod = ClassifierServiceGrpc.getGetDownloadStatusMethod) == null) {
          ClassifierServiceGrpc.getGetDownloadStatusMethod = getGetDownloadStatusMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest, com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "GetDownloadStatus"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("GetDownloadStatus"))
              .build();
        }
      }
    }
    return getGetDownloadStatusMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest,
      com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse> getStartTrainingMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "StartTraining",
      requestType = com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest,
      com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse> getStartTrainingMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest, com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse> getStartTrainingMethod;
    if ((getStartTrainingMethod = ClassifierServiceGrpc.getStartTrainingMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getStartTrainingMethod = ClassifierServiceGrpc.getStartTrainingMethod) == null) {
          ClassifierServiceGrpc.getStartTrainingMethod = getStartTrainingMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest, com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "StartTraining"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("StartTraining"))
              .build();
        }
      }
    }
    return getStartTrainingMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest,
      com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse> getCancelTrainingMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "CancelTraining",
      requestType = com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest,
      com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse> getCancelTrainingMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest, com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse> getCancelTrainingMethod;
    if ((getCancelTrainingMethod = ClassifierServiceGrpc.getCancelTrainingMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getCancelTrainingMethod = ClassifierServiceGrpc.getCancelTrainingMethod) == null) {
          ClassifierServiceGrpc.getCancelTrainingMethod = getCancelTrainingMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest, com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "CancelTraining"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("CancelTraining"))
              .build();
        }
      }
    }
    return getCancelTrainingMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest,
      com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse> getGetTrainingStatusMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "GetTrainingStatus",
      requestType = com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.UNARY)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest,
      com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse> getGetTrainingStatusMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest, com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse> getGetTrainingStatusMethod;
    if ((getGetTrainingStatusMethod = ClassifierServiceGrpc.getGetTrainingStatusMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getGetTrainingStatusMethod = ClassifierServiceGrpc.getGetTrainingStatusMethod) == null) {
          ClassifierServiceGrpc.getGetTrainingStatusMethod = getGetTrainingStatusMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest, com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.UNARY)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "GetTrainingStatus"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("GetTrainingStatus"))
              .build();
        }
      }
    }
    return getGetTrainingStatusMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest,
      com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse> getWatchTrainingMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "WatchTraining",
      requestType = com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.SERVER_STREAMING)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest,
      com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse> getWatchTrainingMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest, com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse> getWatchTrainingMethod;
    if ((getWatchTrainingMethod = ClassifierServiceGrpc.getWatchTrainingMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getWatchTrainingMethod = ClassifierServiceGrpc.getWatchTrainingMethod) == null) {
          ClassifierServiceGrpc.getWatchTrainingMethod = getWatchTrainingMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest, com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.SERVER_STREAMING)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "WatchTraining"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("WatchTraining"))
              .build();
        }
      }
    }
    return getWatchTrainingMethod;
  }

  private static volatile io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest,
      com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse> getWatchDownloadMethod;

  @io.grpc.stub.annotations.RpcMethod(
      fullMethodName = SERVICE_NAME + '/' + "WatchDownload",
      requestType = com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest.class,
      responseType = com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse.class,
      methodType = io.grpc.MethodDescriptor.MethodType.SERVER_STREAMING)
  public static io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest,
      com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse> getWatchDownloadMethod() {
    io.grpc.MethodDescriptor<com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest, com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse> getWatchDownloadMethod;
    if ((getWatchDownloadMethod = ClassifierServiceGrpc.getWatchDownloadMethod) == null) {
      synchronized (ClassifierServiceGrpc.class) {
        if ((getWatchDownloadMethod = ClassifierServiceGrpc.getWatchDownloadMethod) == null) {
          ClassifierServiceGrpc.getWatchDownloadMethod = getWatchDownloadMethod =
              io.grpc.MethodDescriptor.<com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest, com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse>newBuilder()
              .setType(io.grpc.MethodDescriptor.MethodType.SERVER_STREAMING)
              .setFullMethodName(generateFullMethodName(SERVICE_NAME, "WatchDownload"))
              .setSampledToLocalTracing(true)
              .setRequestMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest.getDefaultInstance()))
              .setResponseMarshaller(io.grpc.protobuf.ProtoUtils.marshaller(
                  com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse.getDefaultInstance()))
              .setSchemaDescriptor(new ClassifierServiceMethodDescriptorSupplier("WatchDownload"))
              .build();
        }
      }
    }
    return getWatchDownloadMethod;
  }

  /**
   * Creates a new async stub that supports all call types for the service
   */
  public static ClassifierServiceStub newStub(io.grpc.Channel channel) {
    io.grpc.stub.AbstractStub.StubFactory<ClassifierServiceStub> factory =
      new io.grpc.stub.AbstractStub.StubFactory<ClassifierServiceStub>() {
        @java.lang.Override
        public ClassifierServiceStub newStub(io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
          return new ClassifierServiceStub(channel, callOptions);
        }
      };
    return ClassifierServiceStub.newStub(factory, channel);
  }

  /**
   * Creates a new blocking-style stub that supports all types of calls on the service
   */
  public static ClassifierServiceBlockingV2Stub newBlockingV2Stub(
      io.grpc.Channel channel) {
    io.grpc.stub.AbstractStub.StubFactory<ClassifierServiceBlockingV2Stub> factory =
      new io.grpc.stub.AbstractStub.StubFactory<ClassifierServiceBlockingV2Stub>() {
        @java.lang.Override
        public ClassifierServiceBlockingV2Stub newStub(io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
          return new ClassifierServiceBlockingV2Stub(channel, callOptions);
        }
      };
    return ClassifierServiceBlockingV2Stub.newStub(factory, channel);
  }

  /**
   * Creates a new blocking-style stub that supports unary and streaming output calls on the service
   */
  public static ClassifierServiceBlockingStub newBlockingStub(
      io.grpc.Channel channel) {
    io.grpc.stub.AbstractStub.StubFactory<ClassifierServiceBlockingStub> factory =
      new io.grpc.stub.AbstractStub.StubFactory<ClassifierServiceBlockingStub>() {
        @java.lang.Override
        public ClassifierServiceBlockingStub newStub(io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
          return new ClassifierServiceBlockingStub(channel, callOptions);
        }
      };
    return ClassifierServiceBlockingStub.newStub(factory, channel);
  }

  /**
   * Creates a new ListenableFuture-style stub that supports unary calls on the service
   */
  public static ClassifierServiceFutureStub newFutureStub(
      io.grpc.Channel channel) {
    io.grpc.stub.AbstractStub.StubFactory<ClassifierServiceFutureStub> factory =
      new io.grpc.stub.AbstractStub.StubFactory<ClassifierServiceFutureStub>() {
        @java.lang.Override
        public ClassifierServiceFutureStub newStub(io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
          return new ClassifierServiceFutureStub(channel, callOptions);
        }
      };
    return ClassifierServiceFutureStub.newStub(factory, channel);
  }

  /**
   * <pre>
   * All calls require mTLS, a Keycloak bearer token and a finite deadline.
   * </pre>
   */
  public interface AsyncService {

    /**
     */
    default void getHealth(com.canyouhearme.healthscan.classifier.v1.GetHealthRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetHealthResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getGetHealthMethod(), responseObserver);
    }

    /**
     */
    default void listModels(com.canyouhearme.healthscan.classifier.v1.ListModelsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListModelsResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getListModelsMethod(), responseObserver);
    }

    /**
     */
    default void discoverModels(com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getDiscoverModelsMethod(), responseObserver);
    }

    /**
     * <pre>
     * Loading, activation and unloading require the creator role.
     * </pre>
     */
    default void loadModel(com.canyouhearme.healthscan.classifier.v1.LoadModelRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.LoadModelResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getLoadModelMethod(), responseObserver);
    }

    /**
     */
    default void activateModel(com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getActivateModelMethod(), responseObserver);
    }

    /**
     */
    default void unloadModel(com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getUnloadModelMethod(), responseObserver);
    }

    /**
     */
    default void listDatasets(com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getListDatasetsMethod(), responseObserver);
    }

    /**
     * <pre>
     * Dataset inspection and deletion both require the creator role.
     * </pre>
     */
    default void getDatasetInfo(com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getGetDatasetInfoMethod(), responseObserver);
    }

    /**
     */
    default void deleteDataset(com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getDeleteDatasetMethod(), responseObserver);
    }

    /**
     */
    default void listTrainingJobs(com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getListTrainingJobsMethod(), responseObserver);
    }

    /**
     */
    default void predict(com.canyouhearme.healthscan.classifier.v1.PredictRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.PredictResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getPredictMethod(), responseObserver);
    }

    /**
     */
    default void comparePredictions(com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getComparePredictionsMethod(), responseObserver);
    }

    /**
     * <pre>
     * Creator only. Retry the same request with the same idempotency key.
     * </pre>
     */
    default void startDownload(com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getStartDownloadMethod(), responseObserver);
    }

    /**
     */
    default void getDownloadStatus(com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getGetDownloadStatusMethod(), responseObserver);
    }

    /**
     * <pre>
     * Creator only. Unset training options retain the HTTP defaults.
     * </pre>
     */
    default void startTraining(com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getStartTrainingMethod(), responseObserver);
    }

    /**
     */
    default void cancelTraining(com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getCancelTrainingMethod(), responseObserver);
    }

    /**
     */
    default void getTrainingStatus(com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getGetTrainingStatusMethod(), responseObserver);
    }

    /**
     */
    default void watchTraining(com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getWatchTrainingMethod(), responseObserver);
    }

    /**
     */
    default void watchDownload(com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse> responseObserver) {
      io.grpc.stub.ServerCalls.asyncUnimplementedUnaryCall(getWatchDownloadMethod(), responseObserver);
    }
  }

  /**
   * Base class for the server implementation of the service ClassifierService.
   * <pre>
   * All calls require mTLS, a Keycloak bearer token and a finite deadline.
   * </pre>
   */
  public static abstract class ClassifierServiceImplBase
      implements io.grpc.BindableService, AsyncService {

    @java.lang.Override public final io.grpc.ServerServiceDefinition bindService() {
      return ClassifierServiceGrpc.bindService(this);
    }
  }

  /**
   * A stub to allow clients to do asynchronous rpc calls to service ClassifierService.
   * <pre>
   * All calls require mTLS, a Keycloak bearer token and a finite deadline.
   * </pre>
   */
  public static final class ClassifierServiceStub
      extends io.grpc.stub.AbstractAsyncStub<ClassifierServiceStub> {
    private ClassifierServiceStub(
        io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
      super(channel, callOptions);
    }

    @java.lang.Override
    protected ClassifierServiceStub build(
        io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
      return new ClassifierServiceStub(channel, callOptions);
    }

    /**
     */
    public void getHealth(com.canyouhearme.healthscan.classifier.v1.GetHealthRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetHealthResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getGetHealthMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void listModels(com.canyouhearme.healthscan.classifier.v1.ListModelsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListModelsResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getListModelsMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void discoverModels(com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getDiscoverModelsMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     * <pre>
     * Loading, activation and unloading require the creator role.
     * </pre>
     */
    public void loadModel(com.canyouhearme.healthscan.classifier.v1.LoadModelRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.LoadModelResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getLoadModelMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void activateModel(com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getActivateModelMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void unloadModel(com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getUnloadModelMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void listDatasets(com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getListDatasetsMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     * <pre>
     * Dataset inspection and deletion both require the creator role.
     * </pre>
     */
    public void getDatasetInfo(com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getGetDatasetInfoMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void deleteDataset(com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getDeleteDatasetMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void listTrainingJobs(com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getListTrainingJobsMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void predict(com.canyouhearme.healthscan.classifier.v1.PredictRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.PredictResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getPredictMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void comparePredictions(com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getComparePredictionsMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     * <pre>
     * Creator only. Retry the same request with the same idempotency key.
     * </pre>
     */
    public void startDownload(com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getStartDownloadMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void getDownloadStatus(com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getGetDownloadStatusMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     * <pre>
     * Creator only. Unset training options retain the HTTP defaults.
     * </pre>
     */
    public void startTraining(com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getStartTrainingMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void cancelTraining(com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getCancelTrainingMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void getTrainingStatus(com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncUnaryCall(
          getChannel().newCall(getGetTrainingStatusMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void watchTraining(com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncServerStreamingCall(
          getChannel().newCall(getWatchTrainingMethod(), getCallOptions()), request, responseObserver);
    }

    /**
     */
    public void watchDownload(com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest request,
        io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse> responseObserver) {
      io.grpc.stub.ClientCalls.asyncServerStreamingCall(
          getChannel().newCall(getWatchDownloadMethod(), getCallOptions()), request, responseObserver);
    }
  }

  /**
   * A stub to allow clients to do synchronous rpc calls to service ClassifierService.
   * <pre>
   * All calls require mTLS, a Keycloak bearer token and a finite deadline.
   * </pre>
   */
  public static final class ClassifierServiceBlockingV2Stub
      extends io.grpc.stub.AbstractBlockingStub<ClassifierServiceBlockingV2Stub> {
    private ClassifierServiceBlockingV2Stub(
        io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
      super(channel, callOptions);
    }

    @java.lang.Override
    protected ClassifierServiceBlockingV2Stub build(
        io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
      return new ClassifierServiceBlockingV2Stub(channel, callOptions);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.GetHealthResponse getHealth(com.canyouhearme.healthscan.classifier.v1.GetHealthRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getGetHealthMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ListModelsResponse listModels(com.canyouhearme.healthscan.classifier.v1.ListModelsRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getListModelsMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse discoverModels(com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getDiscoverModelsMethod(), getCallOptions(), request);
    }

    /**
     * <pre>
     * Loading, activation and unloading require the creator role.
     * </pre>
     */
    public com.canyouhearme.healthscan.classifier.v1.LoadModelResponse loadModel(com.canyouhearme.healthscan.classifier.v1.LoadModelRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getLoadModelMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse activateModel(com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getActivateModelMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse unloadModel(com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getUnloadModelMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse listDatasets(com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getListDatasetsMethod(), getCallOptions(), request);
    }

    /**
     * <pre>
     * Dataset inspection and deletion both require the creator role.
     * </pre>
     */
    public com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse getDatasetInfo(com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getGetDatasetInfoMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse deleteDataset(com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getDeleteDatasetMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse listTrainingJobs(com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getListTrainingJobsMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.PredictResponse predict(com.canyouhearme.healthscan.classifier.v1.PredictRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getPredictMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse comparePredictions(com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getComparePredictionsMethod(), getCallOptions(), request);
    }

    /**
     * <pre>
     * Creator only. Retry the same request with the same idempotency key.
     * </pre>
     */
    public com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse startDownload(com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getStartDownloadMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse getDownloadStatus(com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getGetDownloadStatusMethod(), getCallOptions(), request);
    }

    /**
     * <pre>
     * Creator only. Unset training options retain the HTTP defaults.
     * </pre>
     */
    public com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse startTraining(com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getStartTrainingMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse cancelTraining(com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getCancelTrainingMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse getTrainingStatus(com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest request) throws io.grpc.StatusException {
      return io.grpc.stub.ClientCalls.blockingV2UnaryCall(
          getChannel(), getGetTrainingStatusMethod(), getCallOptions(), request);
    }

    /**
     */
    @io.grpc.ExperimentalApi("https://github.com/grpc/grpc-java/issues/10918")
    public io.grpc.stub.BlockingClientCall<?, com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse>
        watchTraining(com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest request) {
      return io.grpc.stub.ClientCalls.blockingV2ServerStreamingCall(
          getChannel(), getWatchTrainingMethod(), getCallOptions(), request);
    }

    /**
     */
    @io.grpc.ExperimentalApi("https://github.com/grpc/grpc-java/issues/10918")
    public io.grpc.stub.BlockingClientCall<?, com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse>
        watchDownload(com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest request) {
      return io.grpc.stub.ClientCalls.blockingV2ServerStreamingCall(
          getChannel(), getWatchDownloadMethod(), getCallOptions(), request);
    }
  }

  /**
   * A stub to allow clients to do limited synchronous rpc calls to service ClassifierService.
   * <pre>
   * All calls require mTLS, a Keycloak bearer token and a finite deadline.
   * </pre>
   */
  public static final class ClassifierServiceBlockingStub
      extends io.grpc.stub.AbstractBlockingStub<ClassifierServiceBlockingStub> {
    private ClassifierServiceBlockingStub(
        io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
      super(channel, callOptions);
    }

    @java.lang.Override
    protected ClassifierServiceBlockingStub build(
        io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
      return new ClassifierServiceBlockingStub(channel, callOptions);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.GetHealthResponse getHealth(com.canyouhearme.healthscan.classifier.v1.GetHealthRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getGetHealthMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ListModelsResponse listModels(com.canyouhearme.healthscan.classifier.v1.ListModelsRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getListModelsMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse discoverModels(com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getDiscoverModelsMethod(), getCallOptions(), request);
    }

    /**
     * <pre>
     * Loading, activation and unloading require the creator role.
     * </pre>
     */
    public com.canyouhearme.healthscan.classifier.v1.LoadModelResponse loadModel(com.canyouhearme.healthscan.classifier.v1.LoadModelRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getLoadModelMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse activateModel(com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getActivateModelMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse unloadModel(com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getUnloadModelMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse listDatasets(com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getListDatasetsMethod(), getCallOptions(), request);
    }

    /**
     * <pre>
     * Dataset inspection and deletion both require the creator role.
     * </pre>
     */
    public com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse getDatasetInfo(com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getGetDatasetInfoMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse deleteDataset(com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getDeleteDatasetMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse listTrainingJobs(com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getListTrainingJobsMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.PredictResponse predict(com.canyouhearme.healthscan.classifier.v1.PredictRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getPredictMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse comparePredictions(com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getComparePredictionsMethod(), getCallOptions(), request);
    }

    /**
     * <pre>
     * Creator only. Retry the same request with the same idempotency key.
     * </pre>
     */
    public com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse startDownload(com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getStartDownloadMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse getDownloadStatus(com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getGetDownloadStatusMethod(), getCallOptions(), request);
    }

    /**
     * <pre>
     * Creator only. Unset training options retain the HTTP defaults.
     * </pre>
     */
    public com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse startTraining(com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getStartTrainingMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse cancelTraining(com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getCancelTrainingMethod(), getCallOptions(), request);
    }

    /**
     */
    public com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse getTrainingStatus(com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest request) {
      return io.grpc.stub.ClientCalls.blockingUnaryCall(
          getChannel(), getGetTrainingStatusMethod(), getCallOptions(), request);
    }

    /**
     */
    public java.util.Iterator<com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse> watchTraining(
        com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest request) {
      return io.grpc.stub.ClientCalls.blockingServerStreamingCall(
          getChannel(), getWatchTrainingMethod(), getCallOptions(), request);
    }

    /**
     */
    public java.util.Iterator<com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse> watchDownload(
        com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest request) {
      return io.grpc.stub.ClientCalls.blockingServerStreamingCall(
          getChannel(), getWatchDownloadMethod(), getCallOptions(), request);
    }
  }

  /**
   * A stub to allow clients to do ListenableFuture-style rpc calls to service ClassifierService.
   * <pre>
   * All calls require mTLS, a Keycloak bearer token and a finite deadline.
   * </pre>
   */
  public static final class ClassifierServiceFutureStub
      extends io.grpc.stub.AbstractFutureStub<ClassifierServiceFutureStub> {
    private ClassifierServiceFutureStub(
        io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
      super(channel, callOptions);
    }

    @java.lang.Override
    protected ClassifierServiceFutureStub build(
        io.grpc.Channel channel, io.grpc.CallOptions callOptions) {
      return new ClassifierServiceFutureStub(channel, callOptions);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.GetHealthResponse> getHealth(
        com.canyouhearme.healthscan.classifier.v1.GetHealthRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getGetHealthMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.ListModelsResponse> listModels(
        com.canyouhearme.healthscan.classifier.v1.ListModelsRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getListModelsMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse> discoverModels(
        com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getDiscoverModelsMethod(), getCallOptions()), request);
    }

    /**
     * <pre>
     * Loading, activation and unloading require the creator role.
     * </pre>
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.LoadModelResponse> loadModel(
        com.canyouhearme.healthscan.classifier.v1.LoadModelRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getLoadModelMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse> activateModel(
        com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getActivateModelMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse> unloadModel(
        com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getUnloadModelMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse> listDatasets(
        com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getListDatasetsMethod(), getCallOptions()), request);
    }

    /**
     * <pre>
     * Dataset inspection and deletion both require the creator role.
     * </pre>
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse> getDatasetInfo(
        com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getGetDatasetInfoMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse> deleteDataset(
        com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getDeleteDatasetMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse> listTrainingJobs(
        com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getListTrainingJobsMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.PredictResponse> predict(
        com.canyouhearme.healthscan.classifier.v1.PredictRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getPredictMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse> comparePredictions(
        com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getComparePredictionsMethod(), getCallOptions()), request);
    }

    /**
     * <pre>
     * Creator only. Retry the same request with the same idempotency key.
     * </pre>
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse> startDownload(
        com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getStartDownloadMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse> getDownloadStatus(
        com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getGetDownloadStatusMethod(), getCallOptions()), request);
    }

    /**
     * <pre>
     * Creator only. Unset training options retain the HTTP defaults.
     * </pre>
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse> startTraining(
        com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getStartTrainingMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse> cancelTraining(
        com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getCancelTrainingMethod(), getCallOptions()), request);
    }

    /**
     */
    public com.google.common.util.concurrent.ListenableFuture<com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse> getTrainingStatus(
        com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest request) {
      return io.grpc.stub.ClientCalls.futureUnaryCall(
          getChannel().newCall(getGetTrainingStatusMethod(), getCallOptions()), request);
    }
  }

  private static final int METHODID_GET_HEALTH = 0;
  private static final int METHODID_LIST_MODELS = 1;
  private static final int METHODID_DISCOVER_MODELS = 2;
  private static final int METHODID_LOAD_MODEL = 3;
  private static final int METHODID_ACTIVATE_MODEL = 4;
  private static final int METHODID_UNLOAD_MODEL = 5;
  private static final int METHODID_LIST_DATASETS = 6;
  private static final int METHODID_GET_DATASET_INFO = 7;
  private static final int METHODID_DELETE_DATASET = 8;
  private static final int METHODID_LIST_TRAINING_JOBS = 9;
  private static final int METHODID_PREDICT = 10;
  private static final int METHODID_COMPARE_PREDICTIONS = 11;
  private static final int METHODID_START_DOWNLOAD = 12;
  private static final int METHODID_GET_DOWNLOAD_STATUS = 13;
  private static final int METHODID_START_TRAINING = 14;
  private static final int METHODID_CANCEL_TRAINING = 15;
  private static final int METHODID_GET_TRAINING_STATUS = 16;
  private static final int METHODID_WATCH_TRAINING = 17;
  private static final int METHODID_WATCH_DOWNLOAD = 18;

  private static final class MethodHandlers<Req, Resp> implements
      io.grpc.stub.ServerCalls.UnaryMethod<Req, Resp>,
      io.grpc.stub.ServerCalls.ServerStreamingMethod<Req, Resp>,
      io.grpc.stub.ServerCalls.ClientStreamingMethod<Req, Resp>,
      io.grpc.stub.ServerCalls.BidiStreamingMethod<Req, Resp> {
    private final AsyncService serviceImpl;
    private final int methodId;

    MethodHandlers(AsyncService serviceImpl, int methodId) {
      this.serviceImpl = serviceImpl;
      this.methodId = methodId;
    }

    @java.lang.Override
    @java.lang.SuppressWarnings("unchecked")
    public void invoke(Req request, io.grpc.stub.StreamObserver<Resp> responseObserver) {
      switch (methodId) {
        case METHODID_GET_HEALTH:
          serviceImpl.getHealth((com.canyouhearme.healthscan.classifier.v1.GetHealthRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetHealthResponse>) responseObserver);
          break;
        case METHODID_LIST_MODELS:
          serviceImpl.listModels((com.canyouhearme.healthscan.classifier.v1.ListModelsRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListModelsResponse>) responseObserver);
          break;
        case METHODID_DISCOVER_MODELS:
          serviceImpl.discoverModels((com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse>) responseObserver);
          break;
        case METHODID_LOAD_MODEL:
          serviceImpl.loadModel((com.canyouhearme.healthscan.classifier.v1.LoadModelRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.LoadModelResponse>) responseObserver);
          break;
        case METHODID_ACTIVATE_MODEL:
          serviceImpl.activateModel((com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse>) responseObserver);
          break;
        case METHODID_UNLOAD_MODEL:
          serviceImpl.unloadModel((com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse>) responseObserver);
          break;
        case METHODID_LIST_DATASETS:
          serviceImpl.listDatasets((com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse>) responseObserver);
          break;
        case METHODID_GET_DATASET_INFO:
          serviceImpl.getDatasetInfo((com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse>) responseObserver);
          break;
        case METHODID_DELETE_DATASET:
          serviceImpl.deleteDataset((com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse>) responseObserver);
          break;
        case METHODID_LIST_TRAINING_JOBS:
          serviceImpl.listTrainingJobs((com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse>) responseObserver);
          break;
        case METHODID_PREDICT:
          serviceImpl.predict((com.canyouhearme.healthscan.classifier.v1.PredictRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.PredictResponse>) responseObserver);
          break;
        case METHODID_COMPARE_PREDICTIONS:
          serviceImpl.comparePredictions((com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse>) responseObserver);
          break;
        case METHODID_START_DOWNLOAD:
          serviceImpl.startDownload((com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse>) responseObserver);
          break;
        case METHODID_GET_DOWNLOAD_STATUS:
          serviceImpl.getDownloadStatus((com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse>) responseObserver);
          break;
        case METHODID_START_TRAINING:
          serviceImpl.startTraining((com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse>) responseObserver);
          break;
        case METHODID_CANCEL_TRAINING:
          serviceImpl.cancelTraining((com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse>) responseObserver);
          break;
        case METHODID_GET_TRAINING_STATUS:
          serviceImpl.getTrainingStatus((com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse>) responseObserver);
          break;
        case METHODID_WATCH_TRAINING:
          serviceImpl.watchTraining((com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse>) responseObserver);
          break;
        case METHODID_WATCH_DOWNLOAD:
          serviceImpl.watchDownload((com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest) request,
              (io.grpc.stub.StreamObserver<com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse>) responseObserver);
          break;
        default:
          throw new AssertionError();
      }
    }

    @java.lang.Override
    @java.lang.SuppressWarnings("unchecked")
    public io.grpc.stub.StreamObserver<Req> invoke(
        io.grpc.stub.StreamObserver<Resp> responseObserver) {
      switch (methodId) {
        default:
          throw new AssertionError();
      }
    }
  }

  public static final io.grpc.ServerServiceDefinition bindService(AsyncService service) {
    return io.grpc.ServerServiceDefinition.builder(getServiceDescriptor())
        .addMethod(
          getGetHealthMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.GetHealthRequest,
              com.canyouhearme.healthscan.classifier.v1.GetHealthResponse>(
                service, METHODID_GET_HEALTH)))
        .addMethod(
          getListModelsMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.ListModelsRequest,
              com.canyouhearme.healthscan.classifier.v1.ListModelsResponse>(
                service, METHODID_LIST_MODELS)))
        .addMethod(
          getDiscoverModelsMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.DiscoverModelsRequest,
              com.canyouhearme.healthscan.classifier.v1.DiscoverModelsResponse>(
                service, METHODID_DISCOVER_MODELS)))
        .addMethod(
          getLoadModelMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.LoadModelRequest,
              com.canyouhearme.healthscan.classifier.v1.LoadModelResponse>(
                service, METHODID_LOAD_MODEL)))
        .addMethod(
          getActivateModelMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.ActivateModelRequest,
              com.canyouhearme.healthscan.classifier.v1.ActivateModelResponse>(
                service, METHODID_ACTIVATE_MODEL)))
        .addMethod(
          getUnloadModelMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.UnloadModelRequest,
              com.canyouhearme.healthscan.classifier.v1.UnloadModelResponse>(
                service, METHODID_UNLOAD_MODEL)))
        .addMethod(
          getListDatasetsMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.ListDatasetsRequest,
              com.canyouhearme.healthscan.classifier.v1.ListDatasetsResponse>(
                service, METHODID_LIST_DATASETS)))
        .addMethod(
          getGetDatasetInfoMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoRequest,
              com.canyouhearme.healthscan.classifier.v1.GetDatasetInfoResponse>(
                service, METHODID_GET_DATASET_INFO)))
        .addMethod(
          getDeleteDatasetMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.DeleteDatasetRequest,
              com.canyouhearme.healthscan.classifier.v1.DeleteDatasetResponse>(
                service, METHODID_DELETE_DATASET)))
        .addMethod(
          getListTrainingJobsMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsRequest,
              com.canyouhearme.healthscan.classifier.v1.ListTrainingJobsResponse>(
                service, METHODID_LIST_TRAINING_JOBS)))
        .addMethod(
          getPredictMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.PredictRequest,
              com.canyouhearme.healthscan.classifier.v1.PredictResponse>(
                service, METHODID_PREDICT)))
        .addMethod(
          getComparePredictionsMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.ComparePredictionsRequest,
              com.canyouhearme.healthscan.classifier.v1.ComparePredictionsResponse>(
                service, METHODID_COMPARE_PREDICTIONS)))
        .addMethod(
          getStartDownloadMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.StartDownloadRequest,
              com.canyouhearme.healthscan.classifier.v1.StartDownloadResponse>(
                service, METHODID_START_DOWNLOAD)))
        .addMethod(
          getGetDownloadStatusMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusRequest,
              com.canyouhearme.healthscan.classifier.v1.GetDownloadStatusResponse>(
                service, METHODID_GET_DOWNLOAD_STATUS)))
        .addMethod(
          getStartTrainingMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.StartTrainingRequest,
              com.canyouhearme.healthscan.classifier.v1.StartTrainingResponse>(
                service, METHODID_START_TRAINING)))
        .addMethod(
          getCancelTrainingMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.CancelTrainingRequest,
              com.canyouhearme.healthscan.classifier.v1.CancelTrainingResponse>(
                service, METHODID_CANCEL_TRAINING)))
        .addMethod(
          getGetTrainingStatusMethod(),
          io.grpc.stub.ServerCalls.asyncUnaryCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusRequest,
              com.canyouhearme.healthscan.classifier.v1.GetTrainingStatusResponse>(
                service, METHODID_GET_TRAINING_STATUS)))
        .addMethod(
          getWatchTrainingMethod(),
          io.grpc.stub.ServerCalls.asyncServerStreamingCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.WatchTrainingRequest,
              com.canyouhearme.healthscan.classifier.v1.WatchTrainingResponse>(
                service, METHODID_WATCH_TRAINING)))
        .addMethod(
          getWatchDownloadMethod(),
          io.grpc.stub.ServerCalls.asyncServerStreamingCall(
            new MethodHandlers<
              com.canyouhearme.healthscan.classifier.v1.WatchDownloadRequest,
              com.canyouhearme.healthscan.classifier.v1.WatchDownloadResponse>(
                service, METHODID_WATCH_DOWNLOAD)))
        .build();
  }

  private static abstract class ClassifierServiceBaseDescriptorSupplier
      implements io.grpc.protobuf.ProtoFileDescriptorSupplier, io.grpc.protobuf.ProtoServiceDescriptorSupplier {
    ClassifierServiceBaseDescriptorSupplier() {}

    @java.lang.Override
    public com.google.protobuf.Descriptors.FileDescriptor getFileDescriptor() {
      return com.canyouhearme.healthscan.classifier.v1.Classifier.getDescriptor();
    }

    @java.lang.Override
    public com.google.protobuf.Descriptors.ServiceDescriptor getServiceDescriptor() {
      return getFileDescriptor().findServiceByName("ClassifierService");
    }
  }

  private static final class ClassifierServiceFileDescriptorSupplier
      extends ClassifierServiceBaseDescriptorSupplier {
    ClassifierServiceFileDescriptorSupplier() {}
  }

  private static final class ClassifierServiceMethodDescriptorSupplier
      extends ClassifierServiceBaseDescriptorSupplier
      implements io.grpc.protobuf.ProtoMethodDescriptorSupplier {
    private final java.lang.String methodName;

    ClassifierServiceMethodDescriptorSupplier(java.lang.String methodName) {
      this.methodName = methodName;
    }

    @java.lang.Override
    public com.google.protobuf.Descriptors.MethodDescriptor getMethodDescriptor() {
      return getServiceDescriptor().findMethodByName(methodName);
    }
  }

  private static volatile io.grpc.ServiceDescriptor serviceDescriptor;

  public static io.grpc.ServiceDescriptor getServiceDescriptor() {
    io.grpc.ServiceDescriptor result = serviceDescriptor;
    if (result == null) {
      synchronized (ClassifierServiceGrpc.class) {
        result = serviceDescriptor;
        if (result == null) {
          serviceDescriptor = result = io.grpc.ServiceDescriptor.newBuilder(SERVICE_NAME)
              .setSchemaDescriptor(new ClassifierServiceFileDescriptorSupplier())
              .addMethod(getGetHealthMethod())
              .addMethod(getListModelsMethod())
              .addMethod(getDiscoverModelsMethod())
              .addMethod(getLoadModelMethod())
              .addMethod(getActivateModelMethod())
              .addMethod(getUnloadModelMethod())
              .addMethod(getListDatasetsMethod())
              .addMethod(getGetDatasetInfoMethod())
              .addMethod(getDeleteDatasetMethod())
              .addMethod(getListTrainingJobsMethod())
              .addMethod(getPredictMethod())
              .addMethod(getComparePredictionsMethod())
              .addMethod(getStartDownloadMethod())
              .addMethod(getGetDownloadStatusMethod())
              .addMethod(getStartTrainingMethod())
              .addMethod(getCancelTrainingMethod())
              .addMethod(getGetTrainingStatusMethod())
              .addMethod(getWatchTrainingMethod())
              .addMethod(getWatchDownloadMethod())
              .build();
        }
      }
    }
    return result;
  }
}
