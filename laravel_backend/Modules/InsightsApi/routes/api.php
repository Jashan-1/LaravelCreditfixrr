<?php

use Illuminate\Support\Facades\Route;
use Modules\InsightsApi\Http\Controllers\InsightsApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('insightsapis', InsightsApiController::class)->names('insightsapi');
});
