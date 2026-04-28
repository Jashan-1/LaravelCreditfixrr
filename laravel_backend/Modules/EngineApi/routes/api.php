<?php

use Illuminate\Support\Facades\Route;
use Modules\EngineApi\Http\Controllers\EngineApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('engineapis', EngineApiController::class)->names('engineapi');
});
